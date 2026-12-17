"""Command line: brief, watch, compare, eval."""
import argparse
import sys

from ci import CIError, ROOT, save_json, save_text
from ci import brief as brief_mod
from ci import changes, compare as compare_mod, evaluate
from ci.sources import gather, load_brands


def _positive(text):
    value = float(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be above 0")
    return value


def _budget(text):
    value = int(text)
    if value < 1000:
        raise argparse.ArgumentTypeError("must be at least 1000")
    return value


def _parser():
    p = argparse.ArgumentParser(prog="python -m ci", description="Competitive intelligence briefs, checked by code.")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief", help="make a brief")
    b.add_argument("slug", nargs="?")
    b.add_argument("--all", action="store_true", help="every brand in brands.json")
    b.add_argument("--dry-run", action="store_true", help="download and show what would be sent; no Claude call")
    b.add_argument("--model", default="claude-opus-5-5")
    b.add_argument("--max-cost", type=_positive, default=2.00, help="cost limit in dollars (default 2.00)")
    b.add_argument("--budget", type=_budget, default=60000, help="estimated tokens of source text (default 60000)")
    w = sub.add_parser("watch", help="see what changed, without Claude")
    w.add_argument("slugs", nargs="*")
    c = sub.add_parser("compare", help="compare saved briefs")
    c.add_argument("slugs", nargs="+")
    e = sub.add_parser("eval", help="score a brief against an answer key")
    e.add_argument("slug", nargs="?")
    return p


def _known(brands, slug):
    if slug not in brands:
        raise CIError('Unknown brand "%s". Known brands: %s' % (slug, ", ".join(sorted(brands))))


def _each(slugs, fn):
    """Run fn for each slug; one failure does not stop the rest. Returns 1 if any failed."""
    code = 0
    for slug in slugs:
        try:
            fn(slug)
        except CIError as e:
            print("%s: %s" % (slug, e), file=sys.stderr)
            code = 1
    return code


def _brief(args, root, brands):
    if bool(args.slug) == bool(args.all):
        raise CIError("give exactly one of a brand name or --all")
    slugs = sorted(brands) if args.all else [args.slug]

    def one(slug):
        _known(brands, slug)
        if args.dry_run:
            print("\n".join(brief_mod.dry_run_text(slug, root, args.model, args.max_cost, args.budget)))
            return
        b = brief_mod.make_brief(slug, root, args.model, args.max_cost, args.budget)
        cost = b["cost_usd"]
        print("%s: %d facts kept, %d removed. Cost %s. Time %s seconds." % (
            slug, len(b["facts"]), len(b["removed"]),
            "$%.2f" % cost if isinstance(cost, (int, float)) else "not reported", b["seconds"]))
        for ext in ("json", "md", "html"):
            print("  " + str(root / "output" / slug / ("brief." + ext)))
    return _each(slugs, one)


def _watch(args, root, brands):
    slugs = args.slugs or sorted(brands)

    def one(slug):
        _known(brands, slug)
        gathered = gather(brands[slug], root)
        path = root / "data" / slug / "last_check.json"
        snap = changes.snapshot(gathered)
        d = changes.diff(changes.load(path), snap)
        print("%s:" % slug)
        for line in changes.describe(d):
            print("  " + line)
        for n in d["new_headlines"]:
            print("  %s | %s | %s" % (n["date"], n["outlet"], n["title"]))
        if gathered["news_error"]:
            print("  Not saved, so nothing is missed next time: the news could not be read (%s)." % gathered["news_error"])
        elif any(x["note"] for x in gathered["documents"]):
            print("  Not saved, so nothing is missed next time: a document could not be re-checked.")
        else:
            save_json(path, snap)
    return _each(slugs, one)


def _compare(args, root, brands):
    if len(set(args.slugs)) < 2:
        raise CIError("compare needs at least two different brands")
    if len(set(args.slugs)) != len(args.slugs):
        raise CIError("compare needs different brands, each named once")
    for s in args.slugs:
        _known(brands, s)
    mdt, htmlt = compare_mod.compare(args.slugs, root)
    stem = root / "output" / ("compare-" + "-".join(args.slugs))
    save_text(str(stem) + ".md", mdt)
    save_text(str(stem) + ".html", htmlt)
    print("%s.md\n%s.html" % (stem, stem))
    return 0


def _eval(args, root, brands):
    keys = root / "eval" / "keys"
    slugs = [args.slug] if args.slug else sorted(p.stem for p in keys.glob("*.json"))
    if not slugs:
        raise CIError("No answer keys found in eval/keys/.")

    def one(slug):
        if not (keys / (slug + ".json")).exists():
            raise CIError("No answer key for %s. Add eval/keys/%s.json." % (slug, slug))
        print("== %s" % slug)
        evaluate.run_eval(slug, root)
    return _each(slugs, one)


def main(argv=None, root=ROOT):
    """Run the command line. Returns the exit code."""
    args = _parser().parse_args(argv)
    try:
        brands = load_brands(root)
        handler = {"brief": _brief, "watch": _watch, "compare": _compare, "eval": _eval}[args.cmd]
        return handler(args, root, brands)
    except CIError as e:
        print(str(e), file=sys.stderr)
        return 1
