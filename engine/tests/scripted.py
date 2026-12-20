"""A test backend that returns hand-written drafts, so the publish path can be tested without a model."""
import json
import re

from minescope.llm import Backend, Completion

NEWS = """The Test Geological Survey has added 2,140 records to its national database of critical mineral deposits, raising the total to 11,860. [F2] The release came out on 17 December 2026. [F1]

## What happened

Survey staff compiled the new entries from state survey files and published mining reports, drawing on 96 state geological surveys. [F8] Lithium makes up 412 of the additions, most of them brine and clay occurrences in the western basins. [F3] Copper porphyry systems account for another 230. [F6]

## Background

A deposit database lists known occurrences of a mineral with their location, type and commodity. Exploration teams use such lists to decide where to look first, and analysts use them to judge how concentrated a supply chain is. The records cover 50 mineral commodities in total. [F2]

## Why it matters for the industry

Rare earth element entries grew by 18 percent compared with the 2024 release. [F4] The survey expects the data to inform exploration planning and supply-chain risk work for copper, graphite and nickel. [F5] For students, the database is a practical tool: it lets you check what is already known about a district before you plan a field visit or a thesis topic.

## Technical and economic points

Brine and clay lithium occurrences need different processing routes from hard-rock spodumene, so the mix of new records matters to anyone estimating future supply. Porphyry copper systems are large, low-grade bodies, and a longer list of them mostly helps early-stage targeting rather than near-term production forecasts.

## What to watch next

The files can be downloaded free of charge under a public domain licence, so researchers can combine them with their own maps. [F7] Watch for regional studies that use the new records to rank exploration targets.
"""

PHD = """Test University's School of Mining is recruiting a PhD student to work on recovering very fine rare earth particles by flotation. [F7] The position is fully funded. [F1]

## About the opportunity

The research focuses on particles finer than 20 micrometres and on collectors that break down naturally after use. [F7] The student will be part of a 12-person research group, with a planned start on 1 October 2027. [F8]

## Who can apply

Both UK and international candidates may apply. [F4] You need, or should be about to complete, a first-class or upper second-class degree in mining engineering, chemical engineering or a closely related field. [F3]

## Funding

Tuition is paid at the international rate, and the student receives 21,000 pounds per year for 3.5 years. [F2]

## Deadline and how to apply

Applications close on 31 January 2027 at 23:59 GMT. [F5] Use the official application page linked in the box above.

## Documents to prepare

The university asks for a CV, a cover letter, transcripts and two referees. [F6]

## Things to check before applying

Read the project description carefully and write to the supervisor before you apply, so your cover letter can speak to the work itself. Check whether your degree classification converts to the UK scale, and ask your referees early.
"""


class ScriptedBackend(Backend):
    name = "scripted"

    def chat(self, system, user, *, max_tokens=1200, temperature=0.4, json_mode=False):
        if json_mode or "Return JSON" in user:
            if "studentship" in user.lower():
                meta = {"title": "Funded PhD in fine rare earth flotation at Test University, closing 31 January 2027",
                        "description": "A funded PhD on flotation of fine rare earth particles: who can apply, the stipend, documents and the 31 January 2027 deadline.",
                        "tags": ["phd", "rare earths", "flotation", "scholarships"],
                        "faqs": [{"q": "Can international students apply?", "a": "Yes. The studentship is open to UK and international applicants."}],
                        "image_alt": "Flotation cell with froth carrying fine mineral particles", "image_description": "A laboratory flotation cell."}
            else:
                meta = {"title": "Survey adds 2,140 records to its critical mineral deposit database",
                        "description": "The Test Geological Survey added 2,140 deposit records, including 412 lithium entries. What changed and why it matters.",
                        "tags": ["critical minerals", "lithium", "rare earths", "exploration"], "faqs": [],
                        "image_alt": "Map of mineral deposit locations", "image_description": "A map with deposit points."}
            return Completion(text=json.dumps(meta))
        return Completion(text=PHD if "studentship" in user.lower() else NEWS)
