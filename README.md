# Court Record Map

**English** · [Português](README.pt-BR.md)

Court Record Map turns the PDF of a court case into a map of the litigation. Every fact, request, issue and decision links to the literal passage of the case file that supports it.

> **Built for Brazilian court cases.** It reads case files from Brazilian court systems (PJe, e-SAJ, eproc, Projudi) and writes the map in Portuguese. A version for Commonwealth jurisdictions is planned. Meanwhile, your AI assistant can adapt it: see [Other countries and languages](#other-countries-and-languages).

[![From the court case PDF to the map](docs/video/court-record-map-flow.gif)](https://arcurirafael.github.io/court-record-map/video/court-record-map-flow.html)

It is a *skill*: instructions and programs that your AI assistant runs on your computer. The analysis follows the Decision Analysis Methodology (*Metodologia de Análise de Decisões*, MAD): who asked for what, what each party argues on each point and what the decisions did with each one.

## What you get

A PDF in four parts:

1. **Chronology and issues.** Phases, acts of each party and decisions, with each point in dispute and the position of the plaintiff, the defendant and the court.
2. **Case network.** How requests, issues, facts, statutes and precedents connect.
3. **Who is who.** Parties, lawyers, the court and other participants.
4. **Sources.** The literal passage behind each item, with filing and page. Each item links to its source and back.

Plus an interactive HTML page: click an item to see its passage.

### Example

| Chronology and issues | Case network |
|---|---|
| [![Chronology and issues](docs/images/01-chronology-and-issues.png)](docs/images/01-chronology-and-issues.png) | [![Case network](docs/images/02-case-network.png)](docs/images/02-case-network.png) |
| **Who is who** | **Sources** |
| [![Who is who](docs/images/03-who-is-who.png)](docs/images/03-who-is-who.png) | [![Sources](docs/images/04-sources.png)](docs/images/04-sources.png) |

The [map in PDF](docs/example/court-record-map-example.pdf) and [interactive HTML](https://arcurirafael.github.io/court-record-map/example/court-record-map-example.html) of a 222-page lawsuit against ANVISA and the Federal Government (União).

## What you need

| Requirement | Details |
|---|---|
| **An AI assistant that runs skills on your computer** | Claude Code (also in the Code tab of the Claude desktop app), Codex, Cursor, OpenCode, Pi or Antigravity. |
| **A TypeSafe API key** | Create one at [typesafe.ai](https://typesafe.ai). Usage is billed to your key. |
| **Python 3.10 or later** | [python.org](https://www.python.org/downloads/). macOS and Linux usually have it. |
| **Chrome, Edge or Chromium** | Generates the final PDF. |
| **Poppler or PyMuPDF** | Reads the case file. The assistant installs it if missing. |
| **The case file** | The whole case in a single PDF. |

## Installation

Ask your assistant:

> Install the Court Record Map skill from https://github.com/arcurirafael/court-record-map and check that everything is ready.

Or run `npx skills add arcurirafael/court-record-map`, or download the repository and run `./instalar.sh` (macOS, Linux) or `.\instalar.ps1` (Windows). Then reopen the assistant.

Step by step for lawyers, in Portuguese: [Guia para advogados](docs/GUIA_ADVOGADOS.md).

## How to use

Write to your assistant:

> Faça o mapa deste processo: [attach the PDF]

The first time, the assistant opens the key file in your text editor. Paste the key after `TYPESAFE_API_KEY=` and save. **Do not paste the key into the chat.**

The map goes to a `court-record-map` folder next to the case PDF.

## Other countries and languages

**A Brazilian case, mapped in English.** Ask your assistant:

> Adapt Court Record Map to write the map in English, labels included, and run it on this case file.

**A case from another country.** Ask your assistant:

> Adapt Court Record Map to [country] court records. Keep the method. Write the map in English, use [country]'s procedural terms and adjust how the skill splits the case file into documents.

What usually changes:

- **Labels:** section titles, phases and parties (*autora/ré* → claimant/defendant).
- **Procedure:** stages and decisions (*liminar*, *sentença*, *embargos de declaração* → interim order, judgment, motion for clarification).
- **File format:** how the export marks where each document starts (PJe signature lines; in a court bundle, the index and tabs).

## Cost and time

**TypeSafe (Jev), on your key.** Jev classifies each passage of the case file and checks the drafted map against it. Measured with Jev 1.16.0, reading and verification included:

| Case size | Reading | Cost per run |
|---|---|---|
| 36 pages | about 2 s | US$ 0.03–0.04 |
| 222 pages | about 6 s | US$ 0.08–0.10 |

Rereading the same case is not charged again.

**Your assistant's model.** A run uses 150,000 to 500,000 tokens, mostly cached. It usually fits within a Claude or ChatGPT (Codex) subscription; on a paid API, expect about US$ 0.20–0.80 per case. Use the most capable model available: the quality of the map depends on the drafting.

**Time.** A 200-page case takes 3 to 8 minutes, from reading to delivery.

## Security and confidentiality

- The key stays in `~/.config/court-record-map/typesafe.env`, readable only by your user, or in the `TYPESAFE_API_KEY` environment variable.
- If the key leaks, create a new one in the TypeSafe dashboard and delete the old one.
- Passages of the case file go to the TypeSafe API and to your assistant's model.

## Limitations

- **Court cases only.** Contracts and legal opinions are not analyzed.
- **One case, one PDF.** A folder with the same case in several files is read as separate filings.
- **Scanned PDFs without a text layer.** Run OCR first; otherwise only a few image pages per filing are read.
- **Criminal cases.** Validated mainly on civil and administrative cases.
- **Claude Cowork.** Needs internet access to `api.typesafe.ai` and, without a browser in its environment, generates only the HTML.

## Documentation

In Portuguese:

- [Guia para advogados](docs/GUIA_ADVOGADOS.md): from the TypeSafe account to the first map.
- [Compatibilidade e custos](docs/COMPATIBILIDADE_E_CUSTOS.md): compatible assistants and usage by case size.
- [Skill instructions](skills/court-record-map/SKILL.md): what the assistant follows.

## License

[MIT](LICENSE). The embedded Archivo and EB Garamond fonts are under the [SIL Open Font License 1.1](skills/court-record-map/assets/fontes/OFL.txt) ([notices](skills/court-record-map/assets/fontes/NOTICE.txt)).
