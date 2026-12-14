# Metric definitions

Definitions for the CDC EHDI 1-3-6 benchmark metrics used in this project. They are taken from CDC's EHDI Hearing Screening and Follow-up Survey (HSFS) annual summaries (survey years 2020 to 2022). Where CDC's wording could not be confirmed, the item is marked **TO VERIFY** instead of guessed.

Source: CDC, National Center on Birth Defects and Developmental Disabilities (NCBDDD), EHDI program. This project is an independent analysis. Use of the material does not imply endorsement by CDC, HHS or the U.S. Government. The source tables are available at no charge on the CDC website. See `DATA_SOURCES.md` for URLs and reuse terms.

## How to read this file

- **Cited page** means a CDC archive page for the 2022 HSFS, at `https://archive.cdc.gov/www_cdc_gov/ncbddd/hearingloss/2022-data/<file>`. The "PAGE n of 14" label is the page number CDC prints on that page. The 2020 and 2021 pages carry the same formulas unless noted.
- **Survey explanations (2019)** means CDC's *2019 CDC EHDI Hearing Screening and Follow-up Survey (HSFS): Explanations*, the instructions that jurisdictions receive with the survey: <https://archive.cdc.gov/www_cdc_gov/ncbddd/hearingloss/2019-data/documents/2019-HSFS-Explanations-508.pdf>. It is the only place I found that states the age rules in days. **I could not find the equivalent document for 2020, 2021 or 2022**, so those rules are marked TO VERIFY for those years.
- HSFS data are **aggregate counts reported by jurisdictions** (55 respondents in 2022: 49 states, 5 territories, 1 district). CDC does not compute ages from dates. Each jurisdiction assigns infants to the age bands before reporting. This project therefore cannot recompute any age; it can only use the banded counts CDC publishes.
- CDC's 2022 summaries use "Deaf or Hard of Hearing (D/HH)" and "Typical Hearing". Earlier years use "permanent hearing loss" and "normal hearing". CDC says the 2022 terms replace the older ones (cited page `01-data-summary.html`, PAGE 2 of 14, "Terminology"). I treat them as the same measure; whether the underlying case definition changed is **TO VERIFY**.
- Data cover infants born in the calendar year, and "any services that infants born in the calendar year 2022 received through 2023, until time of survey reporting" (footnote on pages 02 to 11).

## Age rules (apply to all three benchmarks)

| Item | Rule | Source |
|---|---|---|
| Length of a month | "One month is equal to 30 days." | Survey explanations (2019), Part 1, screening and diagnostic fields |
| Screened before 1 month | 30 days or less. After 1 month is 31 days or more. | Survey explanations (2019), "Passed: Before 1 Month of Age" |
| Diagnosed before 3 months | 90 days or less. | Survey explanations (2019), "Permanent Hearing Loss: Before 3 Months of Age" |
| Diagnosed after 3 months, before 6 months | More than 90 days and up to 180 days. | Same |
| Early intervention (EI) before 6 months | 180 days or less. After 6 months is 181 days or more. | Survey explanations (2019), "Signed IFSP Before 6 Months of Age" |
| Age unknown | A separate "Age Unknown" count exists for each measure. These infants are in the total but in neither the before nor the after band. | Survey explanations (2019) |

Open points, all **TO VERIFY**:

1. Whether the 30, 90 and 180 day rules are unchanged for the 2020 to 2022 surveys. They are confirmed only for 2019.
2. How a jurisdiction counts the days: whether the date of birth is day 0 or day 1, and whether chronological or corrected age is used. The survey explanations I read do not say. The CDC summary pages do not say either.
3. CDC's goal wording is "by 1 month", "by 3 months" and "by 6 months", while the tables say "before" and the 2019 rule is "30 days or less", "90 days or less" and "180 days or less". Whether "before 1 month" and "by 1 month" mean the same cut-off is not stated in the pages I read.
4. For the "no hearing loss before 3 months" band the 2019 explanations say "90 days or less", and for "after 3 months" they say "91 days or more". For the hearing loss bands they use "more than 90 days". These agree with each other.

---

## 1. Screened by 1 month

**CDC wording.** The summary page `04-screen-by-one-month.html` ("2022 Summary of Infants Screened Before 1 Month of Age", PAGE 5 of 14) defines:

> Percent Screened Before 1 Month of Age among Births: (# Total Screened Before 1 Month of Age / # Total Occurrent Births according to EHDI program) x 100

and, as a second measure:

> Percent Screened Before 1 Month of Age among Screened Infants: (# Total Screened Before 1 Month of Age / # Total Screened) x100

| Part | Definition |
|---|---|
| Numerator | Total screened before 1 month of age = infants who **passed** before 1 month + infants who **did not pass** before 1 month. Each is the result of the infant's most recent or final screen, with age at that screen of 30 days or less. |
| Denominator (main measure) | Total occurrent births reported by the EHDI program: live births in the jurisdiction in the calendar year, including infants who later died. Infants born deceased are excluded. |
| Denominator (alternative) | Total screened (pass plus not pass). This is a different measure: timeliness among those screened. |
| Exclusions | None applied to the main measure on page 04. CDC also publishes a separate screening measure that excludes infant deaths and parental refusals ("Percent Screened (excluding infant deaths & parental refusals)", `01-data-summary.html`). That variant is for the overall screening rate, not for the before-1-month rate. |
| Age computation | Age at the most recent or final screen. 30 days or less is "before 1 month". Rule from the 2019 explanations; **TO VERIFY** for 2020 to 2022. |

Related rules from the 2019 explanations. Only the **final screen** is reported: "the last or most recent hearing screening an infant received". An infant screened in hospital and again at two weeks is counted by the two-week result and age.

**Pages.** Main measure: `04-screen-by-one-month.html`, PAGE 5 of 14. National restatement with worked numbers: `01-data-summary.html`, PAGE 2 of 14, "Percent Screened Before 1 Month of Age" (2022: 3,455,915 / 3,616,776 = 95.6%).

**Note on the 2020 page.** The 2020 version of page 04 lists the two "among screened" and "among passed / not passed" measures but I did not see the "among Births" formula in its footnotes. The 2021 and 2022 pages have it. Whether the 2020 table has the same column is **TO VERIFY**.

## 2. Diagnosed by 3 months (among infants who did not pass)

**CDC wording.** `07-diagnosed-by-3-months.html` ("2022 Summary of Infants Not Passing Hearing Screening Diagnosed Before 3 Months of Age", PAGE 8 of 14):

> Percent Diagnosed Before 3 Months of Age among those Not Passing the Screen: (# Total Diagnosed Before 3 Months of Age / # Total Not Pass) x 100

| Part | Definition |
|---|---|
| Numerator | Total diagnosed before 3 months of age = typical hearing (includes transient hearing loss) diagnosed before 3 months + D/HH diagnosed before 3 months. CDC's own check: 22,063 + 3,905 = 25,968 for 2022 (`01-data-summary.html`). The column header on page 07 reads "includes cases of typical hearing, D/HH, and transient hearing loss". |
| Denominator | Total Not Pass. CDC footnote: "Total Not Pass includes infants who did not pass hearing screen ... and infants who missed hearing screen due to being sent straight to diagnostic evaluation" (2022: 2,620 infants). So it is infants not passing the most recent screen plus infants referred straight to diagnostic evaluation. 2022 total: 65,128. |
| Exclusions | None stated for this measure. Infants who died, moved, or whose family declined are **not** removed from the denominator. They fall in "no documented diagnosis" (page `08-no-diagnosis-reasons.html`). |
| Age computation | Age at the first diagnostic appointment at which a diagnosis (hearing loss or no hearing loss) was made. Survey explanations (2019): "only information from the appointment where an initial diagnosis ... was made should be used". Example from CDC: diagnosed at 2 months, updated at 4 months, so counted as "before 3 months". Before 3 months is 90 days or less. **TO VERIFY** for 2020 to 2022. |

**Important differences.** (a) The 1-3-6 diagnosis goal is about infants who did not pass; CDC counts diagnoses of **typical hearing** as "diagnosed" too. A "diagnosed" infant is not necessarily an infant with hearing loss. (b) The 2020 page 07 also has an "among the Diagnosed" measure (# diagnosed before 3 months / # total diagnosed); I do not use it.

**Pages.** `07-diagnosed-by-3-months.html` (PAGE 8 of 14); national numbers on `01-data-summary.html` (PAGE 2 of 14, "Percent Diagnosed Before 3 Months of Age": 25,968 / 65,128 = 39.9%).

**Inconsistency to resolve (TO VERIFY).** The footnote on pages 06, 07 and 08 says Total Not Pass is 61,363 (did not pass) + 2,620 (straight to diagnostic) = 63,983. The tables on the same pages total 65,128, and `01-data-summary.html` gives 62,508 + 2,620 = 65,128. The footnote figure looks stale. I use the table total (65,128) until this is confirmed.

## 3. Enrolled in early intervention by 6 months (among infants identified with hearing loss)

**CDC wording.** `10-early-intervention-by-six-months.html` ("2022 Summary of Infants Identified as Deaf or Hard of Hearing Enrolled in Early Intervention (EI) Before 6 Months of Age", PAGE 11 of 14):

> Percent Enrolled in EI Before 6 Months of Age among those Diagnosed as D/HH: # Total Enrolled in EI Before 6 Months of Age (Part C and Non-Part C) / # Confirmed D/HH) x 100

| Part | Definition |
|---|---|
| Numerator | Total enrolled in EI before 6 months of age = enrolled in Part C EI before 6 months + receiving non-Part C EI before 6 months. 2022: 2,500 + 64 = 2,564. |
| Denominator | Total confirmed D/HH (2022: 6,272). This counts **all** infants confirmed D/HH, including those diagnosed after 6 months of age. It is not limited to infants diagnosed early enough to be enrolled by 6 months. |
| Exclusions | None stated. Infants who died, moved, declined services, or were not eligible for Part C stay in the denominator (see `11-no-early-Intervention-reasons.html`). |
| Age computation | Age at enrollment. 180 days or less is "before 6 months". Survey explanations (2019): "Enrolled before 6 months of age = 180 days or less". **TO VERIFY** for 2020 to 2022. |

**Definition of "enrolled" (partly TO VERIFY).** The 2019 explanations define Part C enrollment as "documentation of an infant with hearing loss with a signed Individual Family Services Plan (IFSP)" and say that what counts as non-Part C enrollment is up to the jurisdiction: "it is the responsibility of jurisdiction to define what constitutes enrollment in non-Part C intervention services." Whether the 2022 column "Total Enrolled in Part C EI Before 6 Months of Age" uses the "signed IFSP" field or the "received services" field from the survey is **TO VERIFY**. The 2019 survey has separate fields for both.

**Pages.** `10-early-intervention-by-six-months.html` (PAGE 11 of 14); national numbers on `01-data-summary.html` (PAGE 2 of 14: 2,564 / 6,272 = 40.9%). The 2020 and 2021 pages state the same denominator but call it "# Permanent Hearing Loss". The 2020 page also has an "among the Enrolled" variant, which I do not use.

---

## 4. LFU (loss to follow-up) and LTD (loss to documentation)

CDC reports "LFU/LTD" as **one combined count**. It does not publish separate LFU and LTD counts. In the HSFS, the combined count is the sum of three reason categories:

> LFU/LTD ... includes cases where infants' families were Contacted but Unresponsive, Unable to Contact, and Unknown.
> (`01-data-summary.html`, PAGE 2 of 14, "Data Notes")

So **LFU/LTD = Contacted but Unresponsive + Unable to Contact + Unknown**, counted at each stage of follow-up. The denominator is different at each stage:

| Stage | Numerator | Denominator | CDC formula (page) |
|---|---|---|---|
| Screening | Unresponsive + Unable to Contact + Unknown (no documented screening) | Total occurrent births reported to the EHDI program | "Percent LFU/LTD among EHDI Births" (`02-summary-of-hearing-screening-among-total-occurrent-births.html`, PAGE 3 of 14; also `05-no-screen-reasons.html`, PAGE 6 of 14) |
| Diagnosis | Unresponsive + Unable to Contact + Unknown (no documented diagnosis) | Total Not Pass (including infants sent straight to diagnostic evaluation) | "Percent LFU/LTD ... among Infants Not Passing Screen" (`06-diagnostics.html`, PAGE 7 of 14; `08-no-diagnosis-reasons.html`, PAGE 9 of 14). 2022: 22,146 / 65,128 = 34.0% |
| Early intervention | Unresponsive + Unable to Contact + Unknown (no documented EI) | Total confirmed D/HH | "Percent LFU/LTD among those Diagnosed as D/HH" (`09-early-Intervention.html`, PAGE 10 of 14; `11-no-early-Intervention-reasons.html`, PAGE 12 of 14). 2022: 1,220 / 6,272 = 19.5% |

**Component definitions** (Survey explanations, 2019; the wording is for the diagnostic stage and the screening and EI stages are parallel):

- **Contacted but Unresponsive.** Two definitions exist and the jurisdiction chose one when it reported. *Revised*: a documented two-way conversation or written communication with the legal parent or guardian in which they acknowledged the recommendation and still did not obtain the service, with individual child-level documentation. *Old*: the family was contacted but there is no documentation of a response, or the family said they would come and missed at least one confirmed appointment.
- **Unable to Contact.** No current or correct contact information (for example returned mail, a disconnected phone, an invalid email address), or the right family is known to be unresponsive but the two criteria for "Unresponsive" are not met.
- **Unknown.** At the diagnostic stage: no documentation of any follow-up diagnostic testing **and** no documented contact with the family. At the screening stage: it is not documented whether the infant was screened, including cases where no results were reported to the jurisdiction.

| Part | Definition |
|---|---|
| Exclusions | Infants whose reason is documented (died, non-resident or moved, medical reasons, family declined, adopted, transferred, audiological diagnosis in process, not eligible for Part C) are **not** LFU/LTD. They remain in the denominator. |
| Age computation | Not applicable. LFU/LTD counts are not age-based. |

**TO VERIFY.**

1. **The narrative meaning of the two terms.** CDC's pages define LFU/LTD operationally (the three categories above) but I did not find a CDC sentence that separately defines "loss to follow-up" and "loss to documentation". The CDC EHDI Guidance Manual may; I have not confirmed it.
2. **Comparability across jurisdictions and years.** Because jurisdictions choose the "revised" or "old" Unresponsive definition, LFU/LTD may not be comparable between jurisdictions. I did not find which jurisdictions used which definition in 2020 to 2022. For 2019 the explanations ask jurisdictions to select one; whether the 2020 to 2022 surveys still do is not confirmed.
3. **Whether "Diagnosis Changed to No Hearing Loss"** (2022 page 11 column) is removed from the EI denominator. It is shown as a reason for no documented EI services, but the formula on that page divides by the full confirmed D/HH count.

---

## Citation list

CDC archive pages, 2022 HSFS (`https://archive.cdc.gov/www_cdc_gov/ncbddd/hearingloss/2022-data/`):

| File | Title | CDC page label |
|---|---|---|
| `01-data-summary.html` | 2022 Summary of National CDC EHDI Data | PAGE 2 of 14 |
| `02-summary-of-hearing-screening-among-total-occurrent-births.html` | 2022 Summary of Hearing Screening Among Total Occurrent Births | PAGE 3 of 14 |
| `04-screen-by-one-month.html` | 2022 Summary of Infants Screened Before 1 Month of Age | PAGE 5 of 14 |
| `05-no-screen-reasons.html` | 2022 Summary of Reasons for No Documented Hearing Screening Among Total Occurrent Births | PAGE 6 of 14 |
| `06-diagnostics.html` | 2022 Summary of Diagnostics Among Infants Not Passing Hearing Screening | PAGE 7 of 14 |
| `07-diagnosed-by-3-months.html` | 2022 Summary of Infants Not Passing Hearing Screening Diagnosed Before 3 Months of Age | PAGE 8 of 14 |
| `08-no-diagnosis-reasons.html` | 2022 Summary of Reasons for No Documented Diagnosis Among Infants Not Passing Hearing Screening | PAGE 9 of 14 |
| `09-early-Intervention.html` | 2022 Summary of Early Intervention (EI) Among Infants Identified as Deaf or Hard of Hearing | PAGE 10 of 14 |
| `10-early-intervention-by-six-months.html` | 2022 Summary of Infants Identified as Deaf or Hard of Hearing Enrolled in Early Intervention (EI) Before 6 Months of Age | PAGE 11 of 14 |
| `11-no-early-Intervention-reasons.html` | 2022 Summary of Reasons for No Documented Early Intervention (EI) Services Among Infants Identified as Deaf or Hard of Hearing | PAGE 12 of 14 |

Other:

- CDC, *2019 CDC EHDI Hearing Screening and Follow-up Survey (HSFS): Explanations*. <https://archive.cdc.gov/www_cdc_gov/ncbddd/hearingloss/2019-data/documents/2019-HSFS-Explanations-508.pdf>
- CDC, EHDI Annual Data Archive (index of the yearly pages). <https://www.cdc.gov/hearing-loss-children/data/ehdi-annual-data-archive.html>
