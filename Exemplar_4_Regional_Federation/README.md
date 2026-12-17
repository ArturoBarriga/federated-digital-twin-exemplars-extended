# Exemplar 4: Regional Federation for the Early Detection of Crop Disease Outbreaks

For a video illustration of the implementation and execution of Exemplar 4, refer to minute 09:26 of the following video: https://youtu.be/AqHc9CWtjuA

## Overview

Three independent cooperatives operate in the same irrigated farming area, each specialized in a different crop: processing tomato, pepper, and rice. The tomato, pepper, and rice cooperatives manage four, three, and five nearby plots, respectively. Some diseases affect several crops, whereas others affect only one. For instance, tomato spotted wilt virus (TSWV) affects both tomato and pepper but not rice, whereas rice blast affects rice but not tomato or pepper.

When an outbreak is detected in a plot, the other plots of the same cooperative must be alerted, since they grow the same crop in the same area, and so must the plots of the other cooperatives whose crops are also susceptible. The cooperatives have therefore signed an agreement to share outbreak alerts, while each of them keeps its own technologies, detection methods, and vocabulary.

Every plot has a Digital Twin (DT) that assesses the health of its plot once a week by default. Every cooperative has a cooperative DT that represents the aggregated health status of its plots. When a plot DT detects a disease, it notifies its cooperative DT, which alerts all the plots of the cooperative, looks up the crops that are susceptible to the disease in a table maintained by its cooperative, and alerts the cooperative DTs of those crops. Alerted plot DTs assess their plots once a day, and return to the weekly frequency after 15 days without new cases.

## Architectural Style

In a regional federation, the DTs are divided into local federations, each supervised by its own manager, and the managers coordinate with each other in a peer-to-peer fashion, without a global orchestrator. This style mirrors the organization of the scenario: each cooperative forms a local federation of plot DTs managed by its cooperative DT, and only the cooperative DTs coordinate with each other. No participant has authority over the cooperatives, so each of them decides which cooperatives it alerts according to its own susceptibility table, and only accepts alerts from the cooperatives listed in the agreement.

## Architecture

The federation comprises fifteen DTs: twelve plot DTs and three cooperative DTs.

- Simulated plots: simulated cameras take four leaf images of each tomato plot every hour. Simulated sensors measure the air temperature, relative humidity, soil moisture, leaf temperature, and leaf wetness of each pepper plot every 5 minutes, and the air temperature, relative humidity, leaf wetness, and floodwater level of each rice plot every 15 minutes.
- Plot DTs: the plot DTs of each cooperative are implemented with a different technology and detect diseases with their own internal services.

  | Cooperative | Plot DTs | Technology | Internal services of each plot DT |
  | ----------- | -------: | ---------- | --------------------------------- |
  | Tomato | 4 | Eclipse Ditto things | Preprocessor service and CNN classification service |
  | Pepper | 3 | NGSI-LD entities in FIWARE Orion-LD | Preprocessor service and SVM classification service |
  | Rice | 5 | AASs in Eclipse BaSyx | CEP engine (Esper) with one expert rule per disease |

- Cooperative DTs: each cooperative DT is an AAS deployed on its own Eclipse BaSyx server. It holds the aggregated health status of the plots of the cooperative and provides two operations: `notify_outbreak`, invoked by the plot DTs of the cooperative, and `outbreak_alert`, which is the AAS interface established in the agreement to exchange alerts between cooperatives. The vocabulary, susceptibility table, and vocabulary mappings of each cooperative are defined in its `config.yaml`.
- Adapters: the tomato and pepper cooperative DTs access their plot DTs through an adapter that maps the AAS onto Ditto and NGSI-LD, respectively. The rice cooperative DT accesses its plot DTs directly, since they are also AASs.
- Agreement: `agreement.yaml` lists the cooperatives that participate in the federation, their crops, the AAS interface of their cooperative DTs, and the hash of the credential that each cooperative must present when it sends an alert.

<img width="889" height="440" alt="fig5" src="https://github.com/user-attachments/assets/f8f341a9-d354-4d90-bb9c-0da91206a631" />

The numbered circles of the figure correspond to the following steps:

1. The simulated cameras and sensors update the plot DTs at different rates.
2. Every plot DT assesses the health of its plot once a week by default, through its internal services.
3. When a tomato plot DT detects tomato spotted wilt virus, it notifies the tomato cooperative DT.
4. The tomato cooperative DT alerts all the plots of the cooperative.
5. The tomato cooperative DT looks up the susceptible crops in its table, and alerts the pepper cooperative DT but not the rice one.
6. The pepper cooperative DT alerts its plots.
7. Alerted plot DTs assess their plots once a day, and return to the weekly frequency after 15 days without new cases.
8. When a rice plot DT detects rice blast, the rice cooperative DT only alerts the plots of its own cooperative.

### Diseases and Vocabularies

Each cooperative names the health status of its plots with its own vocabulary, and a cooperative DT that receives an alert translates the disease into its own vocabulary.

| Cooperative | Vocabulary | Healthy plot | Disease | Susceptible crops |
| ----------- | ---------- | ------------ | ------- | ----------------- |
| Tomato | Common names | `healthy` | `spotted_wilt` (tomato spotted wilt virus) | tomato, pepper |
| | | | `late_blight` (*Phytophthora infestans*) | tomato |
| Pepper | Acronyms of the causal agent | `no_disease` | `TSWV` (tomato spotted wilt virus) | pepper, tomato |
| | | | `PMMoV` (pepper mild mottle virus) | pepper |
| Rice | EPPO codes | `none` | `PYRIOR` (rice blast, *Pyricularia oryzae*) | rice |
| | | | `COCHMI` (brown spot, *Cochliobolus miyabeanus*) | rice |

## Repository Structure

```text
Exemplar_4_Regional_Federation/
├── docker-compose.yml
├── demo.env
├── agreement.yaml
├── architecture.jpg
├── cooperative_dt/
│   ├── init/
│   │   ├── Dockerfile
│   │   └── init.sh
│   └── logic/
│       ├── Dockerfile
│       ├── app.py
│       └── requirements.txt
├── tomato_coop/
│   ├── config.yaml
│   ├── adapter/
│   │   ├── Dockerfile
│   │   └── adapter.py
│   └── plot_dt/
│       ├── init/
│       │   ├── Dockerfile
│       │   └── init.sh
│       ├── simulator/
│       │   ├── images/
│       │   ├── Dockerfile
│       │   ├── requirements.txt
│       │   └── simulator_service.py
│       ├── logic/
│       │   ├── Dockerfile
│       │   ├── app.py
│       │   └── requirements.txt
│       ├── preprocessor/
│       │   ├── dockerfile
│       │   └── preprocessor_service.py
│       └── cnn_model/
│           ├── dockerfile
│           ├── model_service.py
│           └── cnn-model.onnx
├── pepper_coop/
│   ├── config.yaml
│   ├── adapter/
│   │   ├── Dockerfile
│   │   └── adapter.py
│   └── plot_dt/
│       ├── init/
│       │   ├── Dockerfile
│       │   └── init.sh
│       ├── simulator/
│       │   ├── Dockerfile
│       │   ├── requirements.txt
│       │   └── simulator_service.py
│       ├── logic/
│       │   ├── Dockerfile
│       │   ├── app.py
│       │   └── requirements.txt
│       ├── preprocessor/
│       │   ├── dockerfile
│       │   └── preprocessor_service.py
│       └── svm_model/
│           ├── dockerfile
│           ├── model_service.py
│           └── svm-model.pkl
└── rice_coop/
    ├── config.yaml
    └── plot_dt/
        ├── init/
        │   ├── Dockerfile
        │   └── init.sh
        ├── simulator/
        │   ├── Dockerfile
        │   ├── requirements.txt
        │   └── simulator_service.py
        ├── logic/
        │   ├── Dockerfile
        │   ├── app.py
        │   └── requirements.txt
        └── cep_engine/
            ├── Dockerfile
            ├── pom.xml
            ├── rules.epl
            └── src/
                └── CepEngine.java
```

## Requirements

Docker with Compose v2. 

## How to Run

From the root of the repository, enter the folder of this exemplar:

```bash
cd Exemplar_4_Regional_Federation
```

Build and start the containers:

```bash
docker compose build
docker compose up -d
```

With these commands, the exemplar runs with its real periods, which are too long for a demonstration. To observe the whole scenario in a few minutes, start the containers with the accelerated settings of `demo.env` instead:

```bash
docker compose --env-file demo.env up -d
```

| Setting | Real period | With `demo.env` |
| ------- | ----------: | --------------: |
| Capture of the tomato cameras | 1 hour | 30 seconds |
| Reading of the pepper sensors | 5 minutes | 5 seconds |
| Reading of the rice sensors | 15 minutes | 5 seconds |
| Assessment by default | 7 days | 7 minutes |
| Assessment while alerted | 1 day | 1 minute |
| Return to the default frequency | 15 days without new cases | 15 minutes without new cases |

The commands of the following sections are the same in both cases.

## How to Check That the Containers Are Running

To inspect the running containers, execute:

```bash
docker ps
```

The exemplar starts **65 services** in total. The main long-running containers are:

```text
tomato-mongodb  tomato-ditto-policies  tomato-ditto-things  tomato-ditto-thingsearch  tomato-ditto-gateway
tomato-plot1-simulator  tomato-plot1-logic  tomato-plot1-preprocessor  tomato-plot1-cnn-model
tomato-plot2-simulator  tomato-plot2-logic  tomato-plot2-preprocessor  tomato-plot2-cnn-model
tomato-plot3-simulator  tomato-plot3-logic  tomato-plot3-preprocessor  tomato-plot3-cnn-model
tomato-plot4-simulator  tomato-plot4-logic  tomato-plot4-preprocessor  tomato-plot4-cnn-model
tomato-coop-aas  tomato-coop-logic  tomato-adapter

pepper-mongodb  pepper-orion-ld
pepper-plot1-simulator  pepper-plot1-logic  pepper-plot1-preprocessor  pepper-plot1-svm-model
pepper-plot2-simulator  pepper-plot2-logic  pepper-plot2-preprocessor  pepper-plot2-svm-model
pepper-plot3-simulator  pepper-plot3-logic  pepper-plot3-preprocessor  pepper-plot3-svm-model
pepper-coop-aas  pepper-coop-logic  pepper-adapter

rice-plots-aas
rice-plot1-simulator  rice-plot1-logic  rice-plot1-cep-engine
rice-plot2-simulator  rice-plot2-logic  rice-plot2-cep-engine
rice-plot3-simulator  rice-plot3-logic  rice-plot3-cep-engine
rice-plot4-simulator  rice-plot4-logic  rice-plot4-cep-engine
rice-plot5-simulator  rice-plot5-logic  rice-plot5-cep-engine
rice-coop-aas  rice-coop-logic
```

The following initialization containers run once and then exit after creating the DT structures:

```text
tomato-plots-init  pepper-plots-init  rice-plots-init
tomato-coop-init   pepper-coop-init   rice-coop-init
```

Wait around three minutes after startup to allow the initialization containers to create the DTs and the simulators to start pushing data.


## How to Trigger an Outbreak That Affects Two Cooperatives

First, check that the simulators are periodically pushing data to the plot DTs:

```bash
docker compose logs tomato-plot2-simulator
```

To infect tomato plot 2 with tomato spotted wilt virus, execute:

```bash
curl -X POST http://127.0.0.1:9102/inject_disease -H "Content-Type: application/json" -d "{\"disease\":\"spotted_wilt\"}"
```

The plot DT will detect the disease in its next scheduled assessment. To avoid waiting, trigger the assessment manually:

```bash
curl -X POST http://127.0.0.1:8102/assess
```

The tomato cooperative DT alerts its four plots and, according to its susceptibility table, the pepper cooperative DT but not the rice one. The pepper cooperative DT translates the disease into its own vocabulary (`TSWV`) and alerts its three plots. To verify it, check the status of the three cooperative DTs:

```bash
curl http://127.0.0.1:8100/status
curl http://127.0.0.1:8200/status
curl http://127.0.0.1:8300/status
```

The alerted plot DTs increase their assessment frequency from once a week to once a day, which may take up to 30 seconds. For instance, for pepper plot 1:

```bash
curl http://127.0.0.1:8201/state
```

## How to Trigger an Outbreak That Stays within One Cooperative

To set the conditions that favour rice blast in rice plot 3, execute:

```bash
curl -X POST http://127.0.0.1:9303/inject_disease -H "Content-Type: application/json" -d "{\"disease\":\"PYRIOR\"}"
```

The expert rule of rice blast matches after 40 consecutive readings under these conditions, which correspond to 10 hours with the real period of the sensors and to less than 4 minutes with `demo.env`. Then, trigger the assessment manually:

```bash
curl -X POST http://127.0.0.1:8303/assess
```

The rice cooperative DT alerts its five plots, but no other cooperative, since neither tomato nor pepper is susceptible to rice blast:

```bash
curl http://127.0.0.1:8300/status
```

## How to Restore Normal Behavior

To restore the healthy status of the plots, execute:

```bash
curl -X POST http://127.0.0.1:9102/clear_disease -H "Content-Type: application/json" -d "{}"
curl -X POST http://127.0.0.1:9303/clear_disease -H "Content-Type: application/json" -d "{}"
```

Since no new cases are notified, the alerted plot DTs return to the weekly frequency after 15 days, which correspond to 15 minutes with `demo.env`.

## How to Stop the Exemplar

```bash
docker compose down
```
