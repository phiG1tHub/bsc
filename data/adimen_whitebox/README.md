# Adimen-SUMO v2.6 whitebox truth tests

Complete set of **8,010 conjecture-only TPTP files**, with IDs 0001–8010,
downloaded from the official Adimen-SUMO v2.6 release on 2026-09-14.

- `truth_tests/`: all `whiteBoxTruthTestNNNN.adimen.tstp` files, unchanged.
- `adimen.sumo.tstp`: the shared ontology from the same release, unchanged.
- `README.txt`: the upstream release README.
- `SHA256SUMS`: checksums for all extracted upstream files.

Source: [Adimen-SUMO](https://adimen.ehu.eus/web/adimenSUMO).
Archive: [AdimenSUMO2.6.zip](https://adimen.ehu.eus/web/files/AdimenSUMO/AdimenSUMO2.6.zip).
Archive SHA-256: `8bbbfaf0739598f925e47fe5b3a56b3f8e21daf5c73ce774c54fd2c37945acc1`.
The tests come from `AdimenSUMO2.6/E-KIFtoFOF/Goals/`; the ontology comes from
`AdimenSUMO2.6/E-KIFtoFOF/Axioms/`.

Attribution: Javier Álvez, Montserrat Hermo, Paqui Lucio, and German Rigau,
“Automatic White-Box Testing of First-Order Logic Ontologies”, Journal of Logic
and Computation 29(5), 723–751 (2019).
The official download page distributes the package under
[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).

All test IDs were checked for completeness, and every extracted test and the
ontology were compared byte-for-byte against the archive. Both existing
1,000-case splits in `symbol_meaning_proof_guidance` are byte-identical subsets
of this full set.

To select all 8,010 tests from a configuration in `configs/`, set the following
fields in its `runner` section.

```json
{
  "problem_root": "../data/adimen_whitebox/truth_tests",
  "problem_glob": "*.tstp",
  "knowledge_base": "../data/adimen_whitebox/adimen.sumo.tstp",
  "limit": 0
}
```

The experiment runner appends the shared ontology to each conjecture.
Run `sha256sum --check --quiet SHA256SUMS` from this directory to verify the
tests, ontology, and upstream README.
