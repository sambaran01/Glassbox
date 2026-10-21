# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: failure-lab.spec.ts >> experiment Failure Lab presents a verified report and queues bounded analysis
- Location: e2e\failure-lab.spec.ts:222:1

# Error details

```
Error: expect(received).toEqual(expected) // deep equality

- Expected  -  1
+ Received  + 10

- Array []
+ Array [
+   "HTTP 404 http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events",
+   "Failed to load resource: the server responded with a status of 404 (Not Found) {\"url\":\"http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events\",\"line\":0,\"column\":0,\"lineNumber\":0,\"columnNumber\":0}",
+   "HTTP 404 http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events",
+   "Failed to load resource: the server responded with a status of 404 (Not Found) {\"url\":\"http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events\",\"line\":0,\"column\":0,\"lineNumber\":0,\"columnNumber\":0}",
+   "HTTP 404 http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events",
+   "Failed to load resource: the server responded with a status of 404 (Not Found) {\"url\":\"http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events\",\"line\":0,\"column\":0,\"lineNumber\":0,\"columnNumber\":0}",
+   "HTTP 404 http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events",
+   "Failed to load resource: the server responded with a status of 404 (Not Found) {\"url\":\"http://127.0.0.1:4173/api/v1/jobs/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb/events\",\"line\":0,\"column\":0,\"lineNumber\":0,\"columnNumber\":0}",
+ ]
```

# Page snapshot

```yaml
- generic [ref=f4e2]:
  - link "Skip to content" [ref=f4e3] [cursor=pointer]:
    - /url: "#main-content"
  - generic [ref=f4e4]:
    - complementary "Workspace navigation" [ref=f4e5]:
      - link "Glassbox workspace overview" [ref=f4e6] [cursor=pointer]:
        - /url: /workspace
        - img "Glassbox" [ref=f4e8]
        - generic [ref=f4e9]:
          - strong [ref=f4e10]: GLASSBOX
          - generic [ref=f4e11]: See the Data. Understand the Decisions.
      - link "New Project" [ref=f4e12] [cursor=pointer]:
        - /url: /projects
      - generic [ref=f4e16]: WORKSPACE
      - navigation "Main navigation" [ref=f4e17]:
        - link "Datasets" [ref=f4e18] [cursor=pointer]:
          - /url: /datasets
        - link "Experiments" [ref=f4e22] [cursor=pointer]:
          - /url: /experiments
        - link "Model Registry" [ref=f4e26] [cursor=pointer]:
          - /url: /models
        - link "Reports" [ref=f4e30] [cursor=pointer]:
          - /url: /reports
      - generic [ref=f4e34]: EXECUTION
      - navigation "Execution navigation" [ref=f4e35]:
        - link "Jobs" [ref=f4e36] [cursor=pointer]:
          - /url: /jobs
        - link "Predictions" [ref=f4e40] [cursor=pointer]:
          - /url: /predictions
      - generic [ref=f4e44]:
        - link "Settings" [ref=f4e45] [cursor=pointer]:
          - /url: /settings
        - link "Documentation" [ref=f4e49] [cursor=pointer]:
          - /url: /documentation
        - generic [ref=f4e53]:
          - strong [ref=f4e54]: Transparent ML
          - generic [ref=f4e55]: for real data.
        - generic [ref=f4e56]: Local service
        - generic [ref=f4e58]: M6 · service preview
        - generic [ref=f4e59]:
          - text: Uicons by
          - link "Flaticon" [ref=f4e60] [cursor=pointer]:
            - /url: https://www.flaticon.com/uicons
          - text: ·
          - link "About Glassbox" [ref=f4e61] [cursor=pointer]:
            - /url: /welcome
    - generic [ref=f4e62]:
      - banner [ref=f4e63]:
        - generic [ref=f4e64]:
          - button "Collapse sidebar" [ref=f4e65] [cursor=pointer]
          - navigation "Breadcrumb" [ref=f4e68]:
            - list [ref=f4e69]:
              - listitem [ref=f4e70]:
                - link "Workspace" [ref=f4e71] [cursor=pointer]:
                  - /url: /workspace
              - listitem [ref=f4e72]:
                - link "Experiments" [ref=f4e75] [cursor=pointer]:
                  - /url: /experiments
              - listitem [ref=f4e76]:
                - generic [ref=f4e79]: EXP-2026-0…
        - generic [ref=f4e80]:
          - button "Search datasets, experiments, and jobs" [ref=f4e81] [cursor=pointer]:
            - generic [ref=f4e84]: Search records…
          - button "Switch to light mode" [pressed] [ref=f4e85] [cursor=pointer]
      - main [ref=f4e88]:
        - generic [ref=f4e89]:
          - generic [ref=f4e90]:
            - generic [ref=f4e91]: EXPERIMENT WORKSPACE
            - heading "EXP-2026-00001" [level=1] [ref=f4e92]
            - paragraph [ref=f4e93]: synthetic-acceptance.parquet · Binary Classification · seed 42
          - generic [ref=f4e94]:
            - link "Open dataset & EDA" [ref=f4e95] [cursor=pointer]:
              - /url: /datasets/4444444444444444444444444444444444444444444444444444444444444444
            - link "All experiments" [ref=f4e96] [cursor=pointer]:
              - /url: /experiments
        - generic "Recorded experiment provenance" [ref=f4e97]:
          - generic [ref=f4e100]:
            - strong [ref=f4e101]: Dataset registered
            - generic [ref=f4e102]: Oct 20, 2026, 3:30 PM
          - generic [ref=f4e105]:
            - strong [ref=f4e106]: Experiment record
            - generic [ref=f4e107]: Oct 20, 2026, 3:30 PM · Succeeded
          - generic [ref=f4e110]:
            - strong [ref=f4e111]: Training execution
            - generic [ref=f4e112]:
              - link "aaaaaaaaaaaa…" [ref=f4e113] [cursor=pointer]:
                - /url: /jobs/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
              - text: · Succeeded · Oct 20, 2026, 3:30 PM
          - paragraph [ref=f4e114]: This view shows durable dataset, experiment, and training job records. The queue stores the latest progress snapshot, not a complete historical event log; stages without persisted events are not reconstructed here.
        - generic "Experiment sections" [ref=f4e115]:
          - tablist [ref=f4e116]:
            - tab "Overview" [ref=f4e117]
            - tab "Data & EDA" [ref=f4e118]
            - tab "Decisions" [ref=f4e119]
            - tab "Features" [ref=f4e120]
            - tab "Training" [ref=f4e121]
            - tab "Evaluation" [ref=f4e122]
            - tab "Diagnostics" [ref=f4e123]
            - tab "Failure Lab" [selected] [ref=f4e124]
            - tab "Artifacts" [ref=f4e125]
            - tab "History" [ref=f4e126]
          - tabpanel "Failure Lab" [ref=f4e127]:
            - generic [ref=f4e128]:
              - region [ref=f4e129]:
                - generic [ref=f4e130]:
                  - generic [ref=f4e131]:
                    - text: VERIFIED PREDICTIONS
                    - heading "Choose evidence and bounded controls" [level=2] [ref=f4e132]
                    - paragraph [ref=f4e133]: Analysis uses the recorded validation predictions. It does not retrain the model or modify its package.
                  - generic [ref=f4e134]:
                    - generic [ref=f4e135]: Training evidence
                    - combobox "Training evidence" [ref=f4e136]:
                      - option "aaaaaaaaaaaa… · 10/20/2026, 3:30:00 PM" [selected]
                - status [ref=f4e137]:
                  - strong [ref=f4e138]: Server eligibility policy glassbox.failure-feature-eligibility/1
                  - generic [ref=f4e139]: 2 feature(s) approved for cohort search; 5 plan feature(s) withheld by plan exclusions and server safety rules. Browser exclusions can only narrow eligibility.
                - group [ref=f4e140]:
                  - generic "Eligible feature selection 2 selected · maximum 30" [ref=f4e141] [cursor=pointer]:
                    - text: Eligible feature selection
                    - generic [ref=f4e142]: 2 selected · maximum 30
                  - generic [ref=f4e143]:
                    - generic [ref=f4e144]:
                      - checkbox "first" [checked] [ref=f4e145]
                      - generic [ref=f4e146]: first
                    - generic [ref=f4e147]:
                      - checkbox "second" [checked] [ref=f4e148]
                      - generic [ref=f4e149]: second
                - generic [ref=f4e150]:
                  - generic [ref=f4e151]:
                    - generic [ref=f4e152]: Minimum cohort rows
                    - spinbutton "Minimum cohort rows" [ref=f4e153]: "30"
                  - generic [ref=f4e154]:
                    - generic [ref=f4e155]: Maximum findings
                    - spinbutton "Maximum findings" [ref=f4e156]: "20"
                  - generic [ref=f4e157]:
                    - generic [ref=f4e158]: High-confidence threshold
                    - spinbutton "High-confidence threshold" [ref=f4e159]: "0.9"
                  - generic [ref=f4e160]:
                    - checkbox "Evaluate bounded two-feature intersections (maximum 100)" [ref=f4e161]
                    - generic [ref=f4e162]: Evaluate bounded two-feature intersections (maximum 100)
                  - button "Analyze verified predictions" [ref=f4e163] [cursor=pointer]
              - generic [ref=f4e165]:
                - generic [ref=f4e166]: SUCCEEDED
                - generic [ref=f4e168]: Analysis uses the bounded worker; intermediate progress is not fabricated.
              - generic [ref=f4e169]:
                - strong [ref=f4e170]: Observed errors, not causes
                - paragraph [ref=f4e171]: Cohorts describe measured associations in this held-out validation sample. They do not show that a feature caused an error. The validation partition may have informed approved threshold selection or early stopping; it is not the final test lockbox.
              - region [ref=f4e172]:
                - generic [ref=f4e173]:
                  - generic [ref=f4e174]:
                    - text: HELD-OUT PERFORMANCE
                    - heading "Failure overview" [level=2] [ref=f4e175]
                  - generic [ref=f4e176]: binary classification
                - generic [ref=f4e177]:
                  - generic [ref=f4e178]:
                    - generic [ref=f4e179]: Held-out rows
                    - strong [ref=f4e180]: "96"
                  - generic [ref=f4e181]:
                    - generic [ref=f4e182]: Accuracy
                    - strong [ref=f4e183]: 92.7%
                  - generic [ref=f4e184]:
                    - generic [ref=f4e185]: Observed error rate
                    - strong [ref=f4e186]: 7.3%
                  - generic [ref=f4e187]:
                    - generic [ref=f4e188]: Observed errors
                    - strong [ref=f4e189]: "7"
                  - generic [ref=f4e190]:
                    - generic [ref=f4e191]: False positives
                    - strong [ref=f4e192]: "4"
                  - generic [ref=f4e193]:
                    - generic [ref=f4e194]: False negatives
                    - strong [ref=f4e195]: "3"
                - generic [ref=f4e196]:
                  - generic [ref=f4e197]:
                    - heading "Confusion and class performance" [level=3] [ref=f4e198]
                    - generic [ref=f4e199]:
                      - table [ref=f4e200]:
                        - caption [ref=f4e201]: Rows are actual labels; columns are predicted labels.
                        - rowgroup [ref=f4e202]:
                          - row [ref=f4e203]:
                            - columnheader "Actual ↓ / Predicted →" [ref=f4e204]
                            - columnheader "no" [ref=f4e205]
                            - columnheader "yes" [ref=f4e206]
                        - rowgroup [ref=f4e207]:
                          - row [ref=f4e208]:
                            - rowheader "no" [ref=f4e209]
                            - cell "46" [ref=f4e210]
                            - cell "4" [ref=f4e211]
                          - row [ref=f4e212]:
                            - rowheader "yes" [ref=f4e213]
                            - cell "3" [ref=f4e214]
                            - cell "43" [ref=f4e215]
                      - table [ref=f4e217]:
                        - rowgroup [ref=f4e218]:
                          - row [ref=f4e219]:
                            - columnheader "Class" [ref=f4e220]
                            - columnheader "Support" [ref=f4e221]
                            - columnheader "Precision" [ref=f4e222]
                            - columnheader "Recall" [ref=f4e223]
                            - columnheader "F1" [ref=f4e224]
                            - columnheader "Errors" [ref=f4e225]
                        - rowgroup [ref=f4e226]:
                          - row [ref=f4e227]:
                            - rowheader "no" [ref=f4e228]
                            - cell "50" [ref=f4e229]
                            - cell "93.9%" [ref=f4e230]
                            - cell "92.0%" [ref=f4e231]
                            - cell "92.9%" [ref=f4e232]
                            - cell "4" [ref=f4e233]
                          - row [ref=f4e234]:
                            - rowheader "yes" [ref=f4e235]
                            - cell "46" [ref=f4e236]
                            - cell "91.5%" [ref=f4e237]
                            - cell "93.5%" [ref=f4e238]
                            - cell "92.5%" [ref=f4e239]
                            - cell "3" [ref=f4e240]
                  - generic [ref=f4e241]:
                    - heading "Confidence and calibration" [level=3] [ref=f4e242]
                    - generic [ref=f4e243]:
                      - generic [ref=f4e244]:
                        - generic [ref=f4e245]: High-confidence errors
                        - strong [ref=f4e246]: "0"
                      - generic [ref=f4e247]:
                        - generic [ref=f4e248]: High-confidence threshold
                        - strong [ref=f4e249]: 90.0%
                      - generic [ref=f4e250]:
                        - generic [ref=f4e251]: Brier score
                        - strong [ref=f4e252]: "0.0644"
                      - generic [ref=f4e253]:
                        - generic [ref=f4e254]: Expected calibration error
                        - strong [ref=f4e255]: "0.0601"
                      - generic [ref=f4e256]:
                        - generic [ref=f4e257]: Mean true-class probability
                        - strong [ref=f4e258]: "0.8442"
                    - table [ref=f4e260]:
                      - caption [ref=f4e261]: Fixed equal-width top-label confidence bins; descriptive on this validation sample.
                      - rowgroup [ref=f4e262]:
                        - row [ref=f4e263]:
                          - columnheader "Confidence range" [ref=f4e264]
                          - columnheader "Rows" [ref=f4e265]
                          - columnheader "Mean confidence" [ref=f4e266]
                          - columnheader "Accuracy" [ref=f4e267]
                      - rowgroup [ref=f4e268]:
                        - row [ref=f4e269]:
                          - cell "0.0%–10.0%" [ref=f4e270]
                          - cell "0" [ref=f4e271]
                          - cell "—" [ref=f4e272]
                          - cell "—" [ref=f4e273]
                        - row [ref=f4e274]:
                          - cell "10.0%–20.0%" [ref=f4e275]
                          - cell "0" [ref=f4e276]
                          - cell "—" [ref=f4e277]
                          - cell "—" [ref=f4e278]
                        - row [ref=f4e279]:
                          - cell "20.0%–30.0%" [ref=f4e280]
                          - cell "0" [ref=f4e281]
                          - cell "—" [ref=f4e282]
                          - cell "—" [ref=f4e283]
                        - row [ref=f4e284]:
                          - cell "30.0%–40.0%" [ref=f4e285]
                          - cell "0" [ref=f4e286]
                          - cell "—" [ref=f4e287]
                          - cell "—" [ref=f4e288]
                        - row [ref=f4e289]:
                          - cell "40.0%–50.0%" [ref=f4e290]
                          - cell "0" [ref=f4e291]
                          - cell "—" [ref=f4e292]
                          - cell "—" [ref=f4e293]
                        - row [ref=f4e294]:
                          - cell "50.0%–60.0%" [ref=f4e295]
                          - cell "7" [ref=f4e296]
                          - cell "55.1%" [ref=f4e297]
                          - cell "85.7%" [ref=f4e298]
                        - row [ref=f4e299]:
                          - cell "60.0%–70.0%" [ref=f4e300]
                          - cell "11" [ref=f4e301]
                          - cell "65.6%" [ref=f4e302]
                          - cell "63.6%" [ref=f4e303]
                        - row [ref=f4e304]:
                          - cell "70.0%–80.0%" [ref=f4e305]
                          - cell "8" [ref=f4e306]
                          - cell "76.5%" [ref=f4e307]
                          - cell "87.5%" [ref=f4e308]
                        - row [ref=f4e309]:
                          - cell "80.0%–90.0%" [ref=f4e310]
                          - cell "16" [ref=f4e311]
                          - cell "86.2%" [ref=f4e312]
                          - cell "93.8%" [ref=f4e313]
                        - row [ref=f4e314]:
                          - cell "90.0%–100.0%" [ref=f4e315]
                          - cell "54" [ref=f4e316]
                          - cell "97.5%" [ref=f4e317]
                          - cell "100.0%" [ref=f4e318]
                    - paragraph [ref=f4e319]: Calibration and confidence summarize verified probabilities; they do not establish that probabilities are calibrated in future data.
              - region [ref=f4e320]:
                - generic [ref=f4e321]:
                  - generic [ref=f4e322]:
                    - text: RANKED PATTERNS
                    - heading "Cohort explorer" [level=2] [ref=f4e323]
                  - generic [ref=f4e324]: Observed associations
                - paragraph [ref=f4e325]: Intervals and Holm-adjusted tests are shown where supported. Small or exploratory cohorts are labeled; ranking is not a causal or repair recommendation.
                - table [ref=f4e327]:
                  - rowgroup [ref=f4e328]:
                    - row [ref=f4e329]:
                      - columnheader "Observed pattern" [ref=f4e330]
                      - columnheader "Metric" [ref=f4e331]
                      - columnheader "Support" [ref=f4e332]
                      - columnheader "Cohort" [ref=f4e333]
                      - columnheader "Complement" [ref=f4e334]
                      - columnheader "Difference · 95% interval" [ref=f4e335]
                      - columnheader "Evidence status" [ref=f4e336]
                  - rowgroup [ref=f4e337]:
                    - row [ref=f4e338]:
                      - 'cell "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim." [ref=f4e339]':
                        - button "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no" [pressed] [ref=f4e340] [cursor=pointer]
                        - generic [ref=f4e341]: "first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f4e342]
                      - cell "3 · 3.1%" [ref=f4e343]
                      - cell "33.3%" [ref=f4e344]
                      - cell "95.7%" [ref=f4e345]
                      - cell "0.624 · [0.154, 0.898]" [ref=f4e346]
                      - cell "insufficient support exploratory association" [ref=f4e347]:
                        - generic [ref=f4e348]: insufficient support
                        - generic [ref=f4e349]: exploratory association
                    - row [ref=f4e350]:
                      - 'cell "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim." [ref=f4e351]':
                        - button "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes" [ref=f4e352] [cursor=pointer]
                        - generic [ref=f4e353]: "second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f4e354]
                      - cell "2 · 2.1%" [ref=f4e355]
                      - cell "50.0%" [ref=f4e356]
                      - cell "95.5%" [ref=f4e357]
                      - cell "0.455 · [0.035, 0.861]" [ref=f4e358]
                      - cell "insufficient support exploratory association" [ref=f4e359]:
                        - generic [ref=f4e360]: insufficient support
                        - generic [ref=f4e361]: exploratory association
                    - row [ref=f4e362]:
                      - 'cell "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim." [ref=f4e363]':
                        - button "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes" [ref=f4e364] [cursor=pointer]
                        - generic [ref=f4e365]: "first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f4e366]
                      - cell "7 · 7.3%" [ref=f4e367]
                      - cell "71.4%" [ref=f4e368]
                      - cell "97.4%" [ref=f4e369]
                      - cell "0.260 · [0.031, 0.616]" [ref=f4e370]
                      - cell "insufficient support exploratory association" [ref=f4e371]:
                        - generic [ref=f4e372]: insufficient support
                        - generic [ref=f4e373]: exploratory association
                    - row [ref=f4e374]:
                      - 'cell "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim." [ref=f4e375]':
                        - button "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no" [ref=f4e376] [cursor=pointer]
                        - generic [ref=f4e377]: "first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f4e378]
                      - cell "4 · 4.2%" [ref=f4e379]
                      - cell "75.0%" [ref=f4e380]
                      - cell "93.5%" [ref=f4e381]
                      - cell "0.185 · [-0.047, 0.636]" [ref=f4e382]
                      - cell "insufficient support exploratory association" [ref=f4e383]:
                        - generic [ref=f4e384]: insufficient support
                        - generic [ref=f4e385]: exploratory association
                    - row [ref=f4e386]:
                      - 'cell "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim." [ref=f4e387]':
                        - button "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no" [ref=f4e388] [cursor=pointer]
                        - generic [ref=f4e389]: "second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f4e390]
                      - cell "13 · 13.5%" [ref=f4e391]
                      - cell "84.6%" [ref=f4e392]
                      - cell "94.6%" [ref=f4e393]
                      - cell "0.100 · [-0.066, 0.371]" [ref=f4e394]
                      - cell "exploratory low expected count exploratory association" [ref=f4e395]:
                        - generic [ref=f4e396]: exploratory low expected count
                        - generic [ref=f4e397]: exploratory association
              - region [ref=f4e398]:
                - generic [ref=f4e399]:
                  - generic [ref=f4e400]:
                    - text: VERIFIED ROW REFERENCES
                    - heading "Failure inspector" [level=2] [ref=f4e401]
                  - generic [ref=f4e402]: No raw feature values copied
                - paragraph [ref=f4e403]: These are references to verified held-out rows. Feature values are not copied into the report; open the authorized source dataset to inspect the row.
                - paragraph [ref=f4e404]:
                  - text: "Selected pattern:"
                  - strong [ref=f4e405]: first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no
                - table [ref=f4e407]:
                  - rowgroup [ref=f4e408]:
                    - row [ref=f4e409]:
                      - columnheader "Evaluation row" [ref=f4e410]
                      - columnheader "Source row" [ref=f4e411]
                      - columnheader "Actual" [ref=f4e412]
                      - columnheader "Predicted" [ref=f4e413]
                      - columnheader "Confidence" [ref=f4e414]
                      - columnheader "Absolute error" [ref=f4e415]
                      - columnheader "Why included" [ref=f4e416]
                  - rowgroup [ref=f4e417]:
                    - row [ref=f4e418]:
                      - cell [ref=f4e419]:
                        - code [ref=f4e420]: "37"
                      - cell [ref=f4e421]:
                        - code [ref=f4e422]: "153"
                      - cell "no" [ref=f4e423]
                      - cell "yes" [ref=f4e424]
                      - cell "77.4%" [ref=f4e425]
                      - cell "—" [ref=f4e426]
                      - cell "high confidence misclassification" [ref=f4e427]
                    - row [ref=f4e428]:
                      - cell [ref=f4e429]:
                        - code [ref=f4e430]: "76"
                      - cell [ref=f4e431]:
                        - code [ref=f4e432]: "358"
                      - cell "no" [ref=f4e433]
                      - cell "yes" [ref=f4e434]
                      - cell "58.0%" [ref=f4e435]
                      - cell "—" [ref=f4e436]
                      - cell "high confidence misclassification" [ref=f4e437]
              - region [ref=f4e438]:
                - generic [ref=f4e439]:
                  - generic [ref=f4e440]:
                    - text: EVIDENCE BINDING
                    - heading "Provenance and verification" [level=2] [ref=f4e441]
                  - generic [ref=f4e442]: Verified
                - generic [ref=f4e443]:
                  - generic [ref=f4e444]:
                    - generic [ref=f4e445]: Experiment
                    - code [ref=f4e446]: EXP-2026-00001
                  - generic [ref=f4e447]:
                    - generic [ref=f4e448]: Fitted estimator
                    - code [ref=f4e449]: sklearn.linear_model._logistic.LogisticRegression
                  - generic [ref=f4e450]:
                    - generic [ref=f4e451]: Approved candidate
                    - code [ref=f4e452]: logistic
                  - generic [ref=f4e453]:
                    - generic [ref=f4e454]: Task
                    - code [ref=f4e455]: binary classification
                  - generic [ref=f4e456]:
                    - generic [ref=f4e457]: Evaluation partition
                    - code [ref=f4e458]: validation
                  - generic [ref=f4e459]:
                    - generic [ref=f4e460]: Training mode
                    - code [ref=f4e461]: IN_MEMORY
                  - generic [ref=f4e462]:
                    - generic [ref=f4e463]: Dataset SHA-256
                    - code [ref=f4e464]: 00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99
                  - generic [ref=f4e465]:
                    - generic [ref=f4e466]: Schema SHA-256
                    - code [ref=f4e467]: dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d
                  - generic [ref=f4e468]:
                    - generic [ref=f4e469]: Approved plan SHA-256
                    - code [ref=f4e470]: 8b3239d9124d5f7233c53e74270fbf928e4850ed363252f6d392eb92dfc04dfe
                  - generic [ref=f4e471]:
                    - generic [ref=f4e472]: Model SHA-256
                    - code [ref=f4e473]: ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60
                  - generic [ref=f4e474]:
                    - generic [ref=f4e475]: Generated source SHA-256
                    - code [ref=f4e476]: b44acf9ae77d08508f64e47ad1a10014679ff97dfdef275575db6ab693616d21
                  - generic [ref=f4e477]:
                    - generic [ref=f4e478]: Split assignment SHA-256
                    - code [ref=f4e479]: be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732
                  - generic [ref=f4e480]:
                    - generic [ref=f4e481]: Prediction SHA-256
                    - code [ref=f4e482]: d58f7818c990677c124677b8441615c57d67835e56cdeac534ce02b94a24881f
                  - generic [ref=f4e483]:
                    - generic [ref=f4e484]: Package manifest SHA-256
                    - code [ref=f4e485]: 68a69f2b1794b3573fc4fe10c10d65a9a6438ae1e5440e6fbc2e4e6bb9575161
                  - generic [ref=f4e486]:
                    - generic [ref=f4e487]: F1-B report SHA-256
                    - code [ref=f4e488]: 0cce7b5856d1ef084fd25b7c2903eb19ea4d924457cd816307b41ff64ecc0c72
                  - paragraph [ref=f4e489]:
                    - text: "Verification status:"
                    - strong [ref=f4e490]: Verified held-out evidence
                    - text: . Engine glassbox.failure-analysis/1. Report content hash is checked by the API before it is returned.
                - group [ref=f4e491]:
                  - generic "Analysis limitations and coverage" [ref=f4e492] [cursor=pointer]
  - region "Notifications alt+T"
```

# Test source

```ts
  282 |     await page.setViewportSize({ width, height: 1000 });
  283 |     await page.goto(`/experiments/${experimentId}`);
  284 |     const viewportLabTab = page.getByRole("tab", { name: "Failure Lab" });
  285 |     await viewportLabTab.focus();
  286 |     await page.keyboard.press("Enter");
  287 |     await expect(viewportLabTab).toHaveAttribute("aria-selected", "true");
  288 |     await page.getByRole("button", { name: "Analyze verified predictions" }).click();
  289 |     await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  290 |     const layout = await page.evaluate(() => ({
  291 |       viewportWidth: window.innerWidth,
  292 |       documentWidth: document.documentElement.scrollWidth,
  293 |       bodyWidth: document.body.scrollWidth,
  294 |       documentClientWidth: document.documentElement.clientWidth,
  295 |       controlGrids: [...document.querySelectorAll<HTMLElement>(".failure-control-grid")].map((element) => {
  296 |         const rect = element.getBoundingClientRect();
  297 |         const style = getComputedStyle(element);
  298 |         return {
  299 |           left: Math.round(rect.left),
  300 |           right: Math.round(rect.right),
  301 |           width: Math.round(rect.width),
  302 |           scrollWidth: element.scrollWidth,
  303 |           gridTemplateColumns: style.gridTemplateColumns,
  304 |           fields: [...element.querySelectorAll<HTMLElement>(".failure-control-field")].map((field) => {
  305 |             const fieldRect = field.getBoundingClientRect();
  306 |             return {
  307 |               left: Math.round(fieldRect.left),
  308 |               right: Math.round(fieldRect.right),
  309 |               width: Math.round(fieldRect.width),
  310 |               minWidth: getComputedStyle(field).minWidth,
  311 |             };
  312 |           }),
  313 |         };
  314 |       }),
  315 |       failureLabOverflow: [...document.querySelectorAll<HTMLElement>(".failure-lab *")]
  316 |         .filter((element) => !element.closest(".failure-table-scroll"))
  317 |         .map((element) => {
  318 |           const rect = element.getBoundingClientRect();
  319 |           const style = getComputedStyle(element);
  320 |           return {
  321 |             tag: element.tagName,
  322 |             className: typeof element.className === "string" ? element.className : "",
  323 |             text: (element.innerText ?? "").slice(0, 70),
  324 |             left: Math.round(rect.left),
  325 |             right: Math.round(rect.right),
  326 |             width: Math.round(rect.width),
  327 |             clientWidth: element.clientWidth,
  328 |             scrollWidth: element.scrollWidth,
  329 |             minWidth: style.minWidth,
  330 |             whiteSpace: style.whiteSpace,
  331 |             overflowX: style.overflowX,
  332 |           };
  333 |         })
  334 |         .filter((element) => element.right > window.innerWidth + 1 || element.scrollWidth > element.clientWidth + 12)
  335 |         .slice(0, 20),
  336 |       overflow: [...document.querySelectorAll<HTMLElement>("body *")]
  337 |         .map((element) => {
  338 |           const rect = element.getBoundingClientRect();
  339 |           return {
  340 |             tag: element.tagName,
  341 |             className: typeof element.className === "string" ? element.className : "",
  342 |             left: Math.round(rect.left),
  343 |             right: Math.round(rect.right),
  344 |             clientWidth: element.clientWidth,
  345 |             scrollWidth: element.scrollWidth,
  346 |           };
  347 |         })
  348 |         .filter((element) => element.right > window.innerWidth + 1)
  349 |         .sort((left, right) => right.right - left.right)
  350 |         .slice(0, 8),
  351 |       cohortTableAncestors: (() => {
  352 |         const table = document.querySelector<HTMLElement>(".failure-cohort-table");
  353 |         const ancestors: Array<Record<string, string | number>> = [];
  354 |         let element = table;
  355 |         while (element) {
  356 |           const rect = element.getBoundingClientRect();
  357 |           const style = getComputedStyle(element);
  358 |           ancestors.push({
  359 |             tag: element.tagName,
  360 |             className: typeof element.className === "string" ? element.className : "",
  361 |             left: Math.round(rect.left),
  362 |             right: Math.round(rect.right),
  363 |             width: Math.round(rect.width),
  364 |             clientWidth: element.clientWidth,
  365 |             scrollWidth: element.scrollWidth,
  366 |             minWidth: style.minWidth,
  367 |             overflowX: style.overflowX,
  368 |             display: style.display,
  369 |             gridTemplateColumns: style.gridTemplateColumns,
  370 |           });
  371 |           element = element.parentElement;
  372 |         }
  373 |         return ancestors;
  374 |       })(),
  375 |     }));
  376 |     expect(layout.documentWidth, JSON.stringify(layout)).toBeLessThanOrEqual(layout.viewportWidth + 1);
  377 |     await page.screenshot({
  378 |       path: testInfo.outputPath(`failure-lab-${width}.png`),
  379 |       fullPage: true,
  380 |     });
  381 |   }
> 382 |   expect(browserErrors).toEqual([]);
      |                         ^ Error: expect(received).toEqual(expected) // deep equality
  383 | });
  384 | 
```