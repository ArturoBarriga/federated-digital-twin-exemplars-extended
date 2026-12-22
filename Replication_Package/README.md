# Replication Package

Assessment data of the article *"Heterogeneity, autonomy, and distribution: An analytical framework for characterizing and comparing federated digital twins"*, submitted to the journal *Information and Software Technology*.

It covers the evaluation with published approaches (Section 6) and the inter-rater agreement analysis (Section 7). The implementation of the use cases (Section 5) is not part of this package. It is available in the four `Exemplar_*` folders at the [root of this repository](../README.md).

## Structure

```text
Replication_Package
├── published_approaches
│   └── published_FDT_assessments.xlsx
└── inter_rater_agreement
    ├── training
    ├── ratings
    └── analysis
```

## Published Approaches

`published_FDT_assessments.xlsx` contains one sheet per approach, with its reference, the assessed federation, and the following information for each of the fifteen subdimensions:

| Column | Content |
| ------ | ------- |
| Level | Assigned level, as reported in Section 6.3 of the article |
| Location in the publication | Section, page, or figure that contains the evidence |
| Textual evidence | Excerpts from the publication |
| Justification | Rationale of the assigned level |

## Inter-Rater Agreement

Four raters (R1–R4) independently assessed the approaches of Giulianelli et al., Schroeder et al., Liu et al., and Zhou et al. The approach of Vergara-Marcillo et al. was used for training. R1 and R2 are authors of the article, whereas R3 and R4 are not.

- `training`: material provided to the raters and calibration exercise.
- `ratings`: one spreadsheet per rater, with the level, evidence location, and rationale of each assessment.
- `analysis`: script used to compute the agreement measures, and its results.
