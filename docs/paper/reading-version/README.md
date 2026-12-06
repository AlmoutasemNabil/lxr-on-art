# Reading version of the paper

`../counting-the-cost.pdf` and `../counting-the-cost.docx` are built from these files.

- `build.js` reads the tables out of the generated evidence draft (`../paper-draft.txt`) and the Table 3 ratios out of the first study's benchmark summary, so measured values in tables are not retyped. It writes the Word file. The prose is written by hand in this script.
- `fig.py` draws Figure 1 (`fig1.png`).

Rebuild from this folder:

```sh
npm install docx
python3 fig.py fig1.png
node build.js ../paper-draft.txt fig1.png ../counting-the-cost.docx \
  ../../../results/compiled-ownership/benchmark-v6/summary.json
```

Then export the Word file to PDF.

The evidence draft and its numeric provenance map remain the source of truth for measured values. A yellow note in the Word file marks the one item still open before publication.
