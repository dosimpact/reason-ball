---
name: company-overview
description: 기업의 주요 사업과 최근 회계연도 실적을 공시와 함께 소개합니다.
metadata:
  label: 공시 기반 기업 개요
---
Build the company introduction around the exact issuer and requested scope. Use `read_company_filings` for verified fiscal financials and available segments, and the SEC filing content or report tools for business context when available. Use three latest completed fiscal years if the user asks for three. Show fiscal end dates, revenue and its units, and operating profit margin using same-period operating income divided by revenue when both are available. Cite the original filings. Label unavailable periods and do not fill them from another issuer, period or concept.

For a canvas request, use `edit_canvas` with the verified observation IDs to create a business overview and the requested tables or charts. Use comparable periods and distinguish reported segment data from your description of the company's businesses. Honor explicitly requested chat or inline output.
