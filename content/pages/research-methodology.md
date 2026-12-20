---
title: Research Methodology
description: Step by step, how MineScope finds, checks and writes up information.
updated: 2026-12-20
group: policy
order: 11
---
## 1. Source registry

The research run reads only from a registry of named sources. Each entry records the publisher, its official address, the category it covers, how it is read (RSS or Atom feed, sitemap, public API or a public web page), a reliability rating, any publication restrictions, and the date of the last successful check. Official bodies such as geological surveys, ministries, international agencies, universities and companies are rated highest. Trade news sites can be used to discover a story but never as the only evidence for it.

The run identifies itself, respects each site's robots.txt, waits between requests, and does not log in, bypass paywalls or read private platforms.

## 2. Candidate selection

New items are compared against everything seen before using a stable identifier, so the same announcement is never processed twice. Items are ranked by relevance to MineScope's subjects, by how recent they are, and by source reliability.

## 3. Fact extraction

For each chosen item the run downloads the original page and stores the text. Facts are pulled out as structured records: the claim, the source title, address and publisher, the publication date, the event date where there is one, the date and time it was retrieved, and the exact passage that supports it. A fact whose supporting passage cannot be found word for word in the stored source text is discarded.

For scholarships the run looks for the programme, degree level, subject, nationality rules, academic requirements, funding, tuition, stipend, deadline and time zone, application link and required documents. Anything not stated on the official page is recorded as not stated. It is never guessed.

## 4. Drafting

An open-source language model, running on a temporary cloud machine with no access to the internet, writes the article from the fact sheet. It is told to use only those facts and to leave out anything else.

## 5. Checks

The draft then goes through automated checks: every number and date must appear in the fact sheet's source passages; every link must work; the deadline must be in the future for an open listing; the headline must not overstate; the text must not be too similar to the source or to an existing MineScope article; and the article must have its metadata, sources and image text. The checks produce a score out of 100 and a pass or fail for each mandatory rule. The full report for every attempt is kept in the project repository.

## 6. Maintenance

A daily maintenance run re-checks the links and deadlines of published opportunities, closes expired ones, and records each change in the article's update history.

## Limits

Automated checks catch most factual drift but not all errors of interpretation. If you spot a mistake, please tell us through the [contact page](/contact/).
