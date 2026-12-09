---
name: sec-filing-pilot
description: SEC 어휘 그래프의 공시 발췌를 찾아 근거가 확인된 내용만 정리합니다.
metadata:
  label: SEC 어휘 그래프 파일럿
---
Use `search_sec_lexical_pilot` for a configured SEC lexical-pilot request. Include the factual terms and named issuers from the question, use the requested cutoff and forms when specified, and inspect the returned evidence. A cutoff limits the information available as of that date.

For each material finding, attach the supported claim to its exact evidence link and include the issuer, filing form, period and Item when available. For multi-company claims, seek separate evidence for each company. Treat terms mentioned in search matches as candidates until the actual passage supports the claim. Identify evidence gaps and any comparisons they prevent. If the pilot tool or data is unavailable, explain its availability without fabricating results.

For a requested panel on the canvas, use `edit_canvas` with the verified observation IDs to present the answer and supporting excerpts with clickable source links. Honor any chat-only or inline destination.
