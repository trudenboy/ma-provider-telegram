---
id: "0007"
title: "Explicit consent for the hosted Telegram Mini App"
size: S
status: inprogress
priority: P1
effort_minutes: 10
---

## Problem Statement

Accepting the suggested Remote Access URL lets separately deployed JavaScript
handle Telegram sign-in data and an MA token without a deliberate hosting choice.

## Solution Summary

Collect a setup-only choice on the connection form. Keep the existing URL option
and require a fresh choice when editing a setup that uses the project host.

## Acceptance Criteria

1. New setups start with an empty remote URL and an unchecked consent switch.
2. Explain in English and Russian which data the page can read and who hosts it.
3. Remote Access requires a custom HTTPS URL or explicit consent to GitHub Pages.
4. A custom URL takes precedence over the switch. Reject invalid URLs.
5. Auto without a host keeps Direct HTTPS or bot commands available.
6. Direct HTTPS and bot-only never select the hosted URL via the switch.
7. Keep saved custom hosts editable and never infer consent from a saved project URL.

## Test Plan

Exercise the connection step through run_setup with missing, declined and accepted
consent, a custom host, invalid inputs and reconfiguration. Check translations,
then verify the English and Russian self-hosting instructions against the static build.
