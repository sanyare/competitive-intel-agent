# Answer keys

One file per brand: `eval/keys/<slug>.json`, a list of key facts written from the real documents.

Who wrote them: Claude (the coordinator in this build) wrote these keys from the companies' documents, before any brief was run. No person has checked them against the PDFs yet. Treat scores as provisional until someone does.

```json
[
  {"id": "k1", "fact": "Group revenue was EUR 1.5 billion, up 4%",
   "must_match": ["1.5 billion", "4%", ["revenue", "sales"]],
   "source": {"document": "document title", "page": 1}}
]
```

This is an invented example for "Example Brand". Do not use it as a real key.

- `id`: unique within the file.
- `fact`: the fact in plain words, for the reader.
- `must_match`: every entry must match the same single fact. An entry is a number, a string, or a list meaning "any one of these".
- `must_not_match` (optional): a list of strings. A fact containing any of them as whole words is not a hit, even if every `must_match` entry matches.
- `source`: where to find it. For the reader only; it is not scored.

The score looks at each fact's claim and period, not its quote.
