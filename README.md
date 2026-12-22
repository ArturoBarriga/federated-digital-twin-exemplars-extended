This repository contains the implementation of four agricultural federated digital twin exemplars and the replication package of the article *"Heterogeneity, autonomy, and distribution: An analytical framework for characterizing and comparing federated digital twins"*, submitted to the journal *Information and Software Technology*.

Each exemplar implements one of the use cases of the article and follows a different architectural style: centralized (water allocation among farms), hierarchical (precision irrigation within a farm), peer-to-peer (detection of anomalous trees in an orchard), and regional (early detection of crop disease outbreaks across cooperatives). The exemplars are built with open-source digital twin platforms, namely Eclipse Ditto, Eclipse BaSyx, and FIWARE Orion-LD, and are deployed as Docker containers with simulated physical counterparts. Exemplars 1 to 3 were introduced in the Engineering of Digital Twins conference (EDTconf) extended abstract that this article extends, whereas Exemplar 4 is new.

The replication package contains the supporting evidence and justification of each level assigned to the four implemented use cases and to the five published approaches analyzed in the article, as well as the individual assessments of the four raters who participated in the inter-rater agreement analysis.

A video illustrating how each exemplar is implemented and run: https://youtu.be/AqHc9CWtjuA

## Repository Structure

```text
.
├── Exemplar_1_Centralized_Federation
├── Exemplar_2_Hierarchical_Federation
├── Exemplar_3_Peer_to_Peer_Federation
├── Exemplar_4_Regional_Federation
└── Replication_Package
```

## Exemplars

Each folder has its own `README.md` with instructions to build, run, and test that exemplar.

| Exemplar | Architectural style | Introduced in |
| -------- | ------------------- | ------------- |
| [Exemplar 1](./Exemplar_1_Centralized_Federation/README.md) | Centralized | EDTconf paper |
| [Exemplar 2](./Exemplar_2_Hierarchical_Federation/README.md) | Hierarchical | EDTconf paper |
| [Exemplar 3](./Exemplar_3_Peer_to_Peer_Federation/README.md) | Peer-to-peer | EDTconf paper |
| [Exemplar 4](./Exemplar_4_Regional_Federation/README.md) | Regional | Extended version |


## Replication Package

The [Replication_Package](./Replication_Package/README.md) folder contains the assessments of the implemented use cases and of the published approaches, and the data of the inter-rater agreement analysis reported in the article.


## Authors

| Author                | Affiliation                                                                        | Email                                                     | ORCID                                                        |
| --------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------- | ------------------------------------------------------------ |
| **Arturo Barriga**    | Quercus Software Engineering Group, Universidad de Extremadura, Cáceres, Spain     | [arturobc@unex.es](mailto:arturobc@unex.es)               | [0000-0001-5761-9806](https://orcid.org/0000-0001-5761-9806) |
| **Stefan Klikovits**  | Department of Business Informatics, Johannes Kepler University Linz, Linz, Austria | [stefan.klikovits@jku.at](mailto:stefan.klikovits@jku.at) | [0000-0003-4212-7029](https://orcid.org/0000-0003-4212-7029) |
| **Manuel Wimmer**     | Department of Business Informatics, Johannes Kepler University Linz, Linz, Austria | [manuel.wimmer@jku.at](mailto:manuel.wimmer@jku.at)       | [0000-0002-1124-7098](https://orcid.org/0000-0002-1124-7098) |
| **José A. Barriga**   | Quercus Software Engineering Group, Universidad de Extremadura, Cáceres, Spain     | [jose@unex.es](mailto:jose@unex.es)                       | [0000-0001-8377-1860](https://orcid.org/0000-0001-8377-1860) |
| **Pedro J. Clemente** | Quercus Software Engineering Group, Universidad de Extremadura, Cáceres, Spain     | [pjclemente@unex.es](mailto:pjclemente@unex.es)           | [0000-0001-5795-6343](https://orcid.org/0000-0001-5795-6343) |
