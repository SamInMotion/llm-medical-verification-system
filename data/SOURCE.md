# Data source

File: `data/icd10cm_codes_2026.txt`

- Contents: ICD-10-CM codes with their official descriptions, one code per line, written without the decimal point.
- Size: 74,719 lines. SHA-256 of the stored bytes: `a7e2a77e4627ed55c8afe2b8a7ae22efcbab6b6b162d96cf145213772c1246ba`.
- Line endings: CRLF in the stored file.
- Added to this repository on 2026-03-15 in commits `aeef227` and `953e2e3`. The download source was not recorded at upload.
- The layout (a code followed by its description) matches the code descriptions file that CMS publishes each fiscal year at https://www.cms.gov/medicare/coding-billing/icd-10-codes. A match to a specific CMS download has not been verified.
- The file lists billable codes only. Category-level codes such as B96.2 are absent, while B96.20 to B96.29 are present.
- ICD-10-CM is maintained by NCHS and CMS. Reuse terms are those of the publisher and are not covered by this repository's MIT license.
