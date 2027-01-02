# Evidence-First Replies

Trace reading claims to the text and images returned at the time. Check trusted SQL queries against fixtures, compare CSV or JSON results, audit paired records and verify saved Office files. All demonstrations use bundled synthetic data. Python 3.10+ on macOS or Linux.

```sh
efr reading --demo
efr sql --demo
efr paired --demo
efr demo
```

The reading example checks a six-line return against an eight-line source. Later returns are recorded separately. A receipt cannot establish comprehension. PDF extraction uses the optional `pdf` extra.

The shipping query uses the wrong date and folds case. Separate counterexamples expose each defect. The best supported edit must also pass the holdouts. Use `--write-new name.sql` to request a rechecked copy.

`efr diff --demo` deliberately exits 1 with a cell mismatch. For your own inputs use `efr diff expected.csv actual.csv --key id --text`. The `--redact` option limits HTML only.

SQLite fixtures require no extra packages. Optional extras support DuckDB snapshot checks and Office repair. Run reviewed SQL only. The checker is intended for trusted local data.

[Project](https://github.com/ALivingFridge/evidence-first-replies) · MIT · ALivingFridge
