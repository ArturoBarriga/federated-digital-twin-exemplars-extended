# Replication Package

Assessment data of the article *"Heterogeneity, autonomy, and distribution: An analytical framework for characterizing and comparing federated digital twins"*, submitted to the journal *Information and Software Technology*.

It covers the evaluation with implemented use cases (Section 5), the evaluation with published approaches (Section 6), and the inter-rater agreement analysis (Section 7). The implementation of the use cases is available in the four `Exemplar_*` folders at the [root of this repository](../README.md).

## Structure

```text
Replication_Package
├── implemented_use_cases
│   └── implemented_FDT_assessments.xlsx
├── published_approaches
│   └── published_FDT_assessments.xlsx
└── inter_rater_agreement
    ├── training
    ├── ratings
    └── analysis
```

## Implemented Use Cases

The framework was applied to the four use cases implemented by the authors, namely the centralized, hierarchical, peer-to-peer, and regional federations.

`implemented_FDT_assessments.xlsx` documents these assessments in one sheet per use case. Each sheet identifies the exemplar that implements the use case and refers to the sections of the article that describe it. It then includes one row for each of the fifteen subdimensions, with the following columns:

| Column | Content |
| ------ | ------- |
| Level | Assigned level, as reported in Section 5.6 of the article |
| Location in the exemplar | Files of the exemplar that contain the evidence, relative to its folder |
| Justification | Rationale of the assigned level |

## Published Approaches

The framework was applied to five federated digital twin approaches published by other authors, relying exclusively on the information reported in each publication. The approaches belong to different domains, namely healthcare ([Giulianelli et al., 2026](https://doi.org/10.1016/j.future.2025.108219)), oil refining ([Schroeder et al., 2021](https://doi.org/10.1109/JPROC.2020.3032444)), agriculture ([Vergara-Marcillo et al., 2025](https://doi.org/10.1007/978-3-031-97632-2_5)), urban logistics ([Liu et al., 2025](https://doi.org/10.1016/j.ijpe.2025.109772)), and UAV-based target tracking ([Zhou et al., 2023](https://doi.org/10.1109/TMC.2023.3335386)).

`published_FDT_assessments.xlsx` documents these assessments in one sheet per approach. Each sheet gives the full reference of the publication, specifies which federation was assessed, and refers to the section of the article that discusses it. It then includes one row for each of the fifteen subdimensions, with the following columns:

| Column | Content |
| ------ | ------- |
| Level | Assigned level, as reported in Section 6.3 of the article |
| Location in the publication | Section, page, or figure that contains the evidence |
| Textual evidence | Excerpts from the publication |
| Justification | Rationale of the assigned level |

## Inter-Rater Agreement

This analysis examines how consistently different raters apply the assessment criteria of the framework. After a training exercise with the approach of Vergara-Marcillo et al., four raters independently assessed the other four published approaches, relying only on the corresponding publications. Each rater produced 60 assessments, one for each of the fifteen subdimensions of each approach, which were compared without any prior discussion among the raters. R1 and R2 are authors of the article, whereas R3 and R4 are not.

- `training`: material provided to the raters and calibration exercise.
- `ratings`: one spreadsheet per rater, with the level, evidence location, and rationale of each assessment.
- `analysis`: script used to compute the agreement measures, and its results.
