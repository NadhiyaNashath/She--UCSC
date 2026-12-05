# SafeStep problem relevance content

Criterion 1

Use this document to create the problem relevance section before the architecture and demonstration. The main message is that women and girls need practical information for everyday journeys, while incident reporting should protect privacy and produce useful area-level evidence.

## Who the users are

The primary users are women and girls travelling independently in Sri Lanka, including students and workers. SafeStep initially compares walking and driving routes. Travellers need to understand reported incident exposure alongside travel time, and reporters need a way to review their account before submitting it. These are intended user groups, rather than a measured user-study sample. [P1, P2]

Trusted contacts are supporting users who can follow a journey when the traveller enables sharing. Reviewing officers use submitted cases and aggregated maps to support case review and understand reported patterns. [P2]

## Why this problem matters

Harassment can affect where, when and how women travel. The UNFPA report describes respondents changing routes or travel times and avoiding activities. This connects the problem to everyday access to education, work and public life. [S1, printed pp. 28–29]

### Figures 

90% of the women and girls surveyed had experienced sexual harassment on public buses or trains at least once in their lifetime. Only 4% of those affected sought police help. [S1, executive summary, printed pp. 6–7]

The study was conducted in 2015 with 2,500 female respondents aged 15–35 across Sri Lanka. The report carries a 2018 copyright and was published online in March 2019. These are historical findings, not a 2026 estimate. [S1]

Keep the denominators clear: 90% refers to all respondents; 4% refers to those affected. Present them as separate figures with labels. Do not describe 90% as harassment in all public places. The evidence concerns public transport, whereas SafeStep’s initial routing feature covers walking and driving.

## How incidents are reported and help is sought

Existing channels include police complaints, the Police Children and Women Bureau hotline 109, and the Women’s Helpline 1938 for support and assistance. A joint Government of Sri Lanka, Japan and UNFPA campaign in July 2025 promoted both numbers in connection with harassment on public transport and in public spaces. These are distinct services; 1938 should not be labelled a police hotline. [S2]

## Why the current situation falls short

The UNFPA report describes practical difficulty lodging a complaint at the time of an incident. Some complaints were made through parents or relatives. Together with the low proportion seeking police help, this shows that having a reporting channel does not ensure that every experience becomes a formal complaint. [S1, printed pp. 30–31]

For our design, a further need is to turn submitted reports into information a traveller can use before a journey. An individual complaint is not itself a comparison of alternative routes. SafeStep adds route comparisons and aggregated reporting patterns while retaining uncertainty. This is our design rationale, rather than evidence that all existing services lack these capabilities. [P1, P2]

## The practical value of SafeStep

### Reporting with privacy and language support

Users can prepare a text or voice report, review the transcription and redacted text, and submit it. Voice reporting supports Sinhala, Tamil and English. Approximate locations and aggregated maps limit the exposure of individual incidents. This helps turn experiences into usable reports while reducing identifying detail. [P2]

### Making journey trade offs visible

The planner compares walking or driving routes using reported exposure and travel time. It presents checked advice and allows the traveller to consider extra travel time. The practical value is a clearer decision, not a promise that a route is safe. [P2]

### Helping contacts and officers

A traveller can share a private journey link with a trusted contact while sharing is enabled. Officers can review cases and see area-level patterns through the web console. These features support awareness and review; their effect on harassment or crime has not been established. [P2]

## Suggested slide structure

### Who needs SafeStep

Introduce women and girls travelling independently, reporters who need privacy, trusted contacts and reviewing officers.

### The problem and reporting gap

Use the 90% and 4% figures with their exact labels, study year, sample and UNFPA citation.

### Reporting today and its limitations

Name the existing help channels, describe the documented reporting difficulty, and explain the journey-information need.

### Practical value of SafeStep

Connect reporting, route comparisons, sharing and officer review to the needs above. Show the implemented scope.

### Sources

Retain the full references below or put them in speaker notes with short citations on each relevant slide.

### Claims to keep accurate

No reports does not mean a place is safe. Reported exposure is not a verified measure of real-world risk. Do not claim guaranteed safe routes or a proven reduction in harm. SOS dispatch, nearby police lookup and AI follow-up questions after submission remain placeholders. Sinhala and Tamil interface text still needs fluent-speaker review. [P2]

## Sources for figures and claims

[S1] UNFPA Sri Lanka, Does She Travel Safe? Publication dated 1 March 2019. Executive summary pp. 6–7; mobility effects pp. 28–29; reporting difficulties pp. 30–31.

[View source](https://srilanka.unfpa.org/en/publications/does-she-travel-safe)

[S2] Embassy of Japan in Sri Lanka, joint campaign launch with the Government of Sri Lanka and UNFPA, 23 July 2025. Source for the service numbers 109 and 1938.

[View source](https://www.lk.emb-japan.go.jp/itpr_en/11_000001_00654.html)

[P1] Repository: docs/PROJECT_DETAILS.md, section 1 Problem. Starting point for the users and problem framing. Use S1 for the corrected scope of the harassment figure.

[P2] Repository: root README.md, What it does, How it works, and Changes from the proposal. Source for current features and placeholders, checked 5 December 2026.

Full UNFPA report: [Does She Travel Safe PDF](https://srilanka.unfpa.org/sites/default/files/pub-pdf/Online_DoesSheTravelSafe_Report%2001032019-compressed_1.pdf). Page references above use the report’s printed page numbers.
