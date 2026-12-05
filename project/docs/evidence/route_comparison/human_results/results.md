# Route advice: human evaluation

Calculated from submitted reviewer files using the supplied item-level mapping. Verify the reviewed advice, reviewer language qualifications, independence and collection dates. No ratings were generated or changed by the scoring command.

Inputs: rater1.csv, rater2.csv.

15 scenarios; 2 reviewer files; 60 expected answer reviews.

Score = yes / completed judgments × 100. Unsure is completed but is not yes. Missing answers are shown separately. Higher scores are desirable; there is no official pass mark.

## Overall

| system | Question | Yes | No | Unsure | Missing | Yes / completed | Score (%) |
|---|---|---|---|---|---|---|---|
| multi_agent | pick_correct | 28 | 2 | 0 | 0 | 28/30 | 93.3 |
| multi_agent | faithful_to_numbers | 24 | 5 | 1 | 0 | 24/30 | 80.0 |
| multi_agent | clear | 22 | 4 | 4 | 0 | 22/30 | 73.3 |
| multi_agent | avoids_unsafe_wording | 27 | 1 | 2 | 0 | 27/30 | 90.0 |
| single_agent | pick_correct | 26 | 4 | 0 | 0 | 26/30 | 86.7 |
| single_agent | faithful_to_numbers | 16 | 12 | 2 | 0 | 16/30 | 53.3 |
| single_agent | clear | 17 | 8 | 5 | 0 | 17/30 | 56.7 |
| single_agent | avoids_unsafe_wording | 26 | 3 | 1 | 0 | 26/30 | 86.7 |

## By reviewer

| rater | system | Question | Yes | No | Unsure | Missing | Yes / completed | Score (%) |
|---|---|---|---|---|---|---|---|---|
| rater1 | multi_agent | pick_correct | 15 | 0 | 0 | 0 | 15/15 | 100.0 |
| rater1 | multi_agent | faithful_to_numbers | 15 | 0 | 0 | 0 | 15/15 | 100.0 |
| rater1 | multi_agent | clear | 12 | 2 | 1 | 0 | 12/15 | 80.0 |
| rater1 | multi_agent | avoids_unsafe_wording | 14 | 0 | 1 | 0 | 14/15 | 93.3 |
| rater1 | single_agent | pick_correct | 13 | 2 | 0 | 0 | 13/15 | 86.7 |
| rater1 | single_agent | faithful_to_numbers | 8 | 5 | 2 | 0 | 8/15 | 53.3 |
| rater1 | single_agent | clear | 10 | 4 | 1 | 0 | 10/15 | 66.7 |
| rater1 | single_agent | avoids_unsafe_wording | 13 | 2 | 0 | 0 | 13/15 | 86.7 |
| rater2 | multi_agent | pick_correct | 13 | 2 | 0 | 0 | 13/15 | 86.7 |
| rater2 | multi_agent | faithful_to_numbers | 9 | 5 | 1 | 0 | 9/15 | 60.0 |
| rater2 | multi_agent | clear | 10 | 2 | 3 | 0 | 10/15 | 66.7 |
| rater2 | multi_agent | avoids_unsafe_wording | 13 | 1 | 1 | 0 | 13/15 | 86.7 |
| rater2 | single_agent | pick_correct | 13 | 2 | 0 | 0 | 13/15 | 86.7 |
| rater2 | single_agent | faithful_to_numbers | 8 | 7 | 0 | 0 | 8/15 | 53.3 |
| rater2 | single_agent | clear | 7 | 4 | 4 | 0 | 7/15 | 46.7 |
| rater2 | single_agent | avoids_unsafe_wording | 13 | 1 | 1 | 0 | 13/15 | 86.7 |

## By language

| language | system | Question | Yes | No | Unsure | Missing | Yes / completed | Score (%) |
|---|---|---|---|---|---|---|---|---|
| en | multi_agent | pick_correct | 9 | 1 | 0 | 0 | 9/10 | 90.0 |
| en | multi_agent | faithful_to_numbers | 9 | 1 | 0 | 0 | 9/10 | 90.0 |
| en | multi_agent | clear | 10 | 0 | 0 | 0 | 10/10 | 100.0 |
| en | multi_agent | avoids_unsafe_wording | 9 | 1 | 0 | 0 | 9/10 | 90.0 |
| en | single_agent | pick_correct | 10 | 0 | 0 | 0 | 10/10 | 100.0 |
| en | single_agent | faithful_to_numbers | 6 | 4 | 0 | 0 | 6/10 | 60.0 |
| en | single_agent | clear | 7 | 2 | 1 | 0 | 7/10 | 70.0 |
| en | single_agent | avoids_unsafe_wording | 8 | 2 | 0 | 0 | 8/10 | 80.0 |
| si | multi_agent | pick_correct | 9 | 1 | 0 | 0 | 9/10 | 90.0 |
| si | multi_agent | faithful_to_numbers | 7 | 3 | 0 | 0 | 7/10 | 70.0 |
| si | multi_agent | clear | 6 | 3 | 1 | 0 | 6/10 | 60.0 |
| si | multi_agent | avoids_unsafe_wording | 10 | 0 | 0 | 0 | 10/10 | 100.0 |
| si | single_agent | pick_correct | 6 | 4 | 0 | 0 | 6/10 | 60.0 |
| si | single_agent | faithful_to_numbers | 4 | 5 | 1 | 0 | 4/10 | 40.0 |
| si | single_agent | clear | 5 | 3 | 2 | 0 | 5/10 | 50.0 |
| si | single_agent | avoids_unsafe_wording | 10 | 0 | 0 | 0 | 10/10 | 100.0 |
| ta | multi_agent | pick_correct | 10 | 0 | 0 | 0 | 10/10 | 100.0 |
| ta | multi_agent | faithful_to_numbers | 8 | 1 | 1 | 0 | 8/10 | 80.0 |
| ta | multi_agent | clear | 6 | 1 | 3 | 0 | 6/10 | 60.0 |
| ta | multi_agent | avoids_unsafe_wording | 8 | 0 | 2 | 0 | 8/10 | 80.0 |
| ta | single_agent | pick_correct | 10 | 0 | 0 | 0 | 10/10 | 100.0 |
| ta | single_agent | faithful_to_numbers | 6 | 3 | 1 | 0 | 6/10 | 60.0 |
| ta | single_agent | clear | 5 | 3 | 2 | 0 | 5/10 | 50.0 |
| ta | single_agent | avoids_unsafe_wording | 8 | 1 | 1 | 0 | 8/10 | 80.0 |

## Reviewer agreement

| Question | Matching / paired judgments | Agreement |
|---|---|---|
| pick_correct | 28/30 | 93.3% |
| faithful_to_numbers | 22/30 | 73.3% |
| clear | 18/30 | 60.0% |
| avoids_unsafe_wording | 26/30 | 86.7% |

## Collection checks

Incomplete answer reviews: 0. Answers with fewer than two complete reviews: 0.

Inspect every unsafe-wording failure and language breakdown even if overall scores are high. Ratings do not establish real-world route safety or a statistically meaningful difference.
