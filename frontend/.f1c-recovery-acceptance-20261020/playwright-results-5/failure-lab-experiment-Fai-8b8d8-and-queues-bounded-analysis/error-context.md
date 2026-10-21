# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: failure-lab.spec.ts >> experiment Failure Lab presents a verified report and queues bounded analysis
- Location: e2e\failure-lab.spec.ts:222:1

# Error details

```
Error: {"viewportWidth":375,"documentWidth":597,"bodyWidth":597,"documentClientWidth":375,"controlGrids":[{"left":204,"right":342,"width":138,"scrollWidth":322,"gridTemplateColumns":"155px 155px","fields":[{"left":204,"right":359,"width":155,"minWidth":"155px"},{"left":371,"right":526,"width":155,"minWidth":"155px"},{"left":204,"right":359,"width":155,"minWidth":"155px"}]}],"overflow":[{"tag":"TABLE","className":"failure-cohort-table","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"THEAD","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TH","className":"","left":838,"right":1016,"clientWidth":178,"scrollWidth":178},{"tag":"TBODY","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TD","className":"","left":838,"right":1016,"clientWidth":178,"scrollWidth":178},{"tag":"TR","className":"is-selected","left":204,"right":1016,"clientWidth":812,"scrollWidth":812}],"cohortTableAncestors":[{"tag":"TABLE","className":"failure-cohort-table","left":204,"right":1016,"width":812,"clientWidth":812,"scrollWidth":812,"minWidth":"0px","overflowX":"visible","display":"table","gridTemplateColumns":"none"},{"tag":"DIV","className":"failure-table-scroll","left":204,"right":383,"width":179,"clientWidth":179,"scrollWidth":812,"minWidth":"auto","overflowX":"auto","display":"block","gridTemplateColumns":"none"},{"tag":"SECTION","className":"failure-report-section","left":189,"right":357,"width":168,"clientWidth":166,"scrollWidth":253,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"178.969px"},{"tag":"DIV","className":"failure-lab","left":189,"right":357,"width":168,"clientWidth":168,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"167.719px"},{"tag":"DIV","className":"tabs-content mt-4 focus-visible:outline-none","left":189,"right":357,"width":168,"clientWidth":168,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"experiment-tabs","left":189,"right":357,"width":168,"clientWidth":168,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"MAIN","className":"main-content","left":171,"right":375,"width":204,"clientWidth":204,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"workspace","left":171,"right":375,"width":204,"clientWidth":204,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"app-frame","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"BODY","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"320px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"HTML","className":"dark","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"0px","overflowX":"clip","display":"block","gridTemplateColumns":"none"}]}

expect(received).toBeLessThanOrEqual(expected)

Expected: <= 376
Received:    597
```

# Page snapshot

```yaml
- generic [ref=e2]:
  - link "Skip to content" [ref=e3] [cursor=pointer]:
    - /url: "#main-content"
  - generic [ref=e4]:
    - complementary "Workspace navigation" [ref=e5]:
      - link "Glassbox workspace overview" [ref=e6] [cursor=pointer]:
        - /url: /workspace
        - img "Glassbox" [ref=e8]
        - strong [ref=e10]: GLASSBOX
      - link "New Project" [ref=e11] [cursor=pointer]:
        - /url: /projects
      - generic [ref=e15]: WORKSPACE
      - navigation "Main navigation" [ref=e16]:
        - link "Datasets" [ref=e17] [cursor=pointer]:
          - /url: /datasets
        - link "Experiments" [ref=e21] [cursor=pointer]:
          - /url: /experiments
        - link "Model Registry" [ref=e25] [cursor=pointer]:
          - /url: /models
        - link "Reports" [ref=e29] [cursor=pointer]:
          - /url: /reports
      - generic [ref=e33]: EXECUTION
      - navigation "Execution navigation" [ref=e34]:
        - link "Jobs" [ref=e35] [cursor=pointer]:
          - /url: /jobs
        - link "Predictions" [ref=e39] [cursor=pointer]:
          - /url: /predictions
      - generic [ref=e43]:
        - link "Settings" [ref=e44] [cursor=pointer]:
          - /url: /settings
        - link "Documentation" [ref=e48] [cursor=pointer]:
          - /url: /documentation
        - generic [ref=e52]: Local service
        - generic [ref=e54]: M6 · service preview
        - generic [ref=e55]:
          - text: Uicons by
          - link "Flaticon" [ref=e56] [cursor=pointer]:
            - /url: https://www.flaticon.com/uicons
          - text: ·
          - link "About Glassbox" [ref=e57] [cursor=pointer]:
            - /url: /welcome
    - generic [ref=e58]:
      - banner [ref=e59]:
        - generic [ref=e60]:
          - button "Open navigation" [ref=e61] [cursor=pointer]
          - navigation "Breadcrumb" [ref=e64]:
            - list [ref=e65]:
              - listitem [ref=e66]:
                - link "Workspace" [ref=e67] [cursor=pointer]:
                  - /url: /workspace
              - listitem [ref=e68]:
                - link "Experiments" [ref=e71] [cursor=pointer]:
                  - /url: /experiments
              - listitem [ref=e72]:
                - generic [ref=e75]: EXP-2026-0…
        - generic [ref=e76]:
          - button "Search datasets, experiments, and jobs" [ref=e77] [cursor=pointer]
          - button "Switch to light mode" [pressed] [ref=e80] [cursor=pointer]
      - main [ref=e83]:
        - generic [ref=e84]:
          - generic [ref=e85]:
            - generic [ref=e86]: EXPERIMENT WORKSPACE
            - heading "EXP-2026-00001" [level=1] [ref=e87]
            - paragraph [ref=e88]: synthetic-acceptance.parquet · Binary Classification · seed 42
          - generic [ref=e89]:
            - link "Open dataset & EDA" [ref=e90] [cursor=pointer]:
              - /url: /datasets/4444444444444444444444444444444444444444444444444444444444444444
            - link "All experiments" [ref=e91] [cursor=pointer]:
              - /url: /experiments
        - generic "Recorded experiment provenance" [ref=e92]:
          - generic [ref=e95]:
            - strong [ref=e96]: Dataset registered
            - generic [ref=e97]: Oct 20, 2026, 3:30 PM
          - generic [ref=e100]:
            - strong [ref=e101]: Experiment record
            - generic [ref=e102]: Oct 20, 2026, 3:30 PM · Succeeded
          - generic [ref=e105]:
            - strong [ref=e106]: Training execution
            - generic [ref=e107]:
              - link "aaaaaaaaaaaa…" [ref=e108] [cursor=pointer]:
                - /url: /jobs/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
              - text: · Succeeded · Oct 20, 2026, 3:30 PM
          - paragraph [ref=e109]: This view shows durable dataset, experiment, and training job records. The queue stores the latest progress snapshot, not a complete historical event log; stages without persisted events are not reconstructed here.
        - generic "Experiment sections" [ref=e110]:
          - tablist [ref=e111]:
            - tab "Overview" [ref=e112]
            - tab "Data & EDA" [ref=e113]
            - tab "Decisions" [ref=e114]
            - tab "Features" [ref=e115]
            - tab "Training" [ref=e116]
            - tab "Evaluation" [ref=e117]
            - tab "Diagnostics" [ref=e118]
            - tab "Failure Lab" [selected] [ref=e119]
            - tab "Artifacts" [ref=e120]
            - tab "History" [ref=e121]
          - tabpanel "Failure Lab" [ref=e122]:
            - generic [ref=e123]:
              - region [ref=e124]:
                - generic [ref=e125]:
                  - generic [ref=e126]:
                    - text: VERIFIED PREDICTIONS
                    - heading "Choose evidence and bounded controls" [level=2] [ref=e127]
                    - paragraph [ref=e128]: Analysis uses the recorded validation predictions. It does not retrain the model or modify its package.
                  - generic [ref=e129]:
                    - generic [ref=e130]: Training evidence
                    - combobox "Training evidence" [ref=e131]:
                      - option "aaaaaaaaaaaa… · 10/20/2026, 3:30:00 PM" [selected]
                - status [ref=e132]:
                  - strong [ref=e133]: Server eligibility policy glassbox.failure-feature-eligibility/1
                  - generic [ref=e134]: 2 feature(s) approved for cohort search; 5 plan feature(s) withheld by plan exclusions and server safety rules. Browser exclusions can only narrow eligibility.
                - group [ref=e135]:
                  - generic "Eligible feature selection 2 selected · maximum 30" [ref=e136] [cursor=pointer]:
                    - text: Eligible feature selection
                    - generic [ref=e137]: 2 selected · maximum 30
                  - generic [ref=e138]:
                    - generic [ref=e139]:
                      - checkbox "first" [checked] [ref=e140]
                      - generic [ref=e141]: first
                    - generic [ref=e142]:
                      - checkbox "second" [checked] [ref=e143]
                      - generic [ref=e144]: second
                - generic [ref=e145]:
                  - generic [ref=e146]:
                    - generic [ref=e147]: Minimum cohort rows
                    - spinbutton "Minimum cohort rows" [ref=e148]: "30"
                  - generic [ref=e149]:
                    - generic [ref=e150]: Maximum findings
                    - spinbutton "Maximum findings" [ref=e151]: "20"
                  - generic [ref=e152]:
                    - generic [ref=e153]: High-confidence threshold
                    - spinbutton "High-confidence threshold" [ref=e154]: "0.9"
                  - generic [ref=e155]:
                    - checkbox "Evaluate bounded two-feature intersections (maximum 100)" [ref=e156]
                    - generic [ref=e157]: Evaluate bounded two-feature intersections (maximum 100)
                  - button "Analyze verified predictions" [ref=e158] [cursor=pointer]
              - generic [ref=e160]:
                - generic [ref=e161]: SUCCEEDED
                - generic [ref=e163]: Analysis uses the bounded worker; intermediate progress is not fabricated.
              - generic [ref=e164]:
                - strong [ref=e165]: Observed errors, not causes
                - paragraph [ref=e166]: Cohorts describe measured associations in this held-out validation sample. They do not show that a feature caused an error. The validation partition may have informed approved threshold selection or early stopping; it is not the final test lockbox.
              - region [ref=e167]:
                - generic [ref=e168]:
                  - generic [ref=e169]:
                    - text: HELD-OUT PERFORMANCE
                    - heading "Failure overview" [level=2] [ref=e170]
                  - generic [ref=e171]: binary classification
                - generic [ref=e172]:
                  - generic [ref=e173]:
                    - generic [ref=e174]: Held-out rows
                    - strong [ref=e175]: "96"
                  - generic [ref=e176]:
                    - generic [ref=e177]: Accuracy
                    - strong [ref=e178]: 92.7%
                  - generic [ref=e179]:
                    - generic [ref=e180]: Observed error rate
                    - strong [ref=e181]: 7.3%
                  - generic [ref=e182]:
                    - generic [ref=e183]: Observed errors
                    - strong [ref=e184]: "7"
                  - generic [ref=e185]:
                    - generic [ref=e186]: False positives
                    - strong [ref=e187]: "4"
                  - generic [ref=e188]:
                    - generic [ref=e189]: False negatives
                    - strong [ref=e190]: "3"
                - generic [ref=e191]:
                  - generic [ref=e192]:
                    - heading "Confusion and class performance" [level=3] [ref=e193]
                    - generic [ref=e194]:
                      - table [ref=e195]:
                        - caption [ref=e196]: Rows are actual labels; columns are predicted labels.
                        - rowgroup [ref=e197]:
                          - row [ref=e198]:
                            - columnheader "Actual ↓ / Predicted →" [ref=e199]
                            - columnheader "no" [ref=e200]
                            - columnheader "yes" [ref=e201]
                        - rowgroup [ref=e202]:
                          - row [ref=e203]:
                            - rowheader "no" [ref=e204]
                            - cell "46" [ref=e205]
                            - cell "4" [ref=e206]
                          - row [ref=e207]:
                            - rowheader "yes" [ref=e208]
                            - cell "3" [ref=e209]
                            - cell "43" [ref=e210]
                      - table [ref=e212]:
                        - rowgroup [ref=e213]:
                          - row [ref=e214]:
                            - columnheader "Class" [ref=e215]
                            - columnheader "Support" [ref=e216]
                            - columnheader "Precision" [ref=e217]
                            - columnheader "Recall" [ref=e218]
                            - columnheader "F1" [ref=e219]
                            - columnheader "Errors" [ref=e220]
                        - rowgroup [ref=e221]:
                          - row [ref=e222]:
                            - rowheader "no" [ref=e223]
                            - cell "50" [ref=e224]
                            - cell "93.9%" [ref=e225]
                            - cell "92.0%" [ref=e226]
                            - cell "92.9%" [ref=e227]
                            - cell "4" [ref=e228]
                          - row [ref=e229]:
                            - rowheader "yes" [ref=e230]
                            - cell "46" [ref=e231]
                            - cell "91.5%" [ref=e232]
                            - cell "93.5%" [ref=e233]
                            - cell "92.5%" [ref=e234]
                            - cell "3" [ref=e235]
                  - generic [ref=e236]:
                    - heading "Confidence and calibration" [level=3] [ref=e237]
                    - generic [ref=e238]:
                      - generic [ref=e239]:
                        - generic [ref=e240]: High-confidence errors
                        - strong [ref=e241]: "0"
                      - generic [ref=e242]:
                        - generic [ref=e243]: High-confidence threshold
                        - strong [ref=e244]: 90.0%
                      - generic [ref=e245]:
                        - generic [ref=e246]: Brier score
                        - strong [ref=e247]: "0.0644"
                      - generic [ref=e248]:
                        - generic [ref=e249]: Expected calibration error
                        - strong [ref=e250]: "0.0601"
                      - generic [ref=e251]:
                        - generic [ref=e252]: Mean true-class probability
                        - strong [ref=e253]: "0.8442"
                    - table [ref=e255]:
                      - caption [ref=e256]: Fixed equal-width top-label confidence bins; descriptive on this validation sample.
                      - rowgroup [ref=e257]:
                        - row [ref=e258]:
                          - columnheader "Confidence range" [ref=e259]
                          - columnheader "Rows" [ref=e260]
                          - columnheader "Mean confidence" [ref=e261]
                          - columnheader "Accuracy" [ref=e262]
                      - rowgroup [ref=e263]:
                        - row [ref=e264]:
                          - cell "0.0%–10.0%" [ref=e265]
                          - cell "0" [ref=e266]
                          - cell "—" [ref=e267]
                          - cell "—" [ref=e268]
                        - row [ref=e269]:
                          - cell "10.0%–20.0%" [ref=e270]
                          - cell "0" [ref=e271]
                          - cell "—" [ref=e272]
                          - cell "—" [ref=e273]
                        - row [ref=e274]:
                          - cell "20.0%–30.0%" [ref=e275]
                          - cell "0" [ref=e276]
                          - cell "—" [ref=e277]
                          - cell "—" [ref=e278]
                        - row [ref=e279]:
                          - cell "30.0%–40.0%" [ref=e280]
                          - cell "0" [ref=e281]
                          - cell "—" [ref=e282]
                          - cell "—" [ref=e283]
                        - row [ref=e284]:
                          - cell "40.0%–50.0%" [ref=e285]
                          - cell "0" [ref=e286]
                          - cell "—" [ref=e287]
                          - cell "—" [ref=e288]
                        - row [ref=e289]:
                          - cell "50.0%–60.0%" [ref=e290]
                          - cell "7" [ref=e291]
                          - cell "55.1%" [ref=e292]
                          - cell "85.7%" [ref=e293]
                        - row [ref=e294]:
                          - cell "60.0%–70.0%" [ref=e295]
                          - cell "11" [ref=e296]
                          - cell "65.6%" [ref=e297]
                          - cell "63.6%" [ref=e298]
                        - row [ref=e299]:
                          - cell "70.0%–80.0%" [ref=e300]
                          - cell "8" [ref=e301]
                          - cell "76.5%" [ref=e302]
                          - cell "87.5%" [ref=e303]
                        - row [ref=e304]:
                          - cell "80.0%–90.0%" [ref=e305]
                          - cell "16" [ref=e306]
                          - cell "86.2%" [ref=e307]
                          - cell "93.8%" [ref=e308]
                        - row [ref=e309]:
                          - cell "90.0%–100.0%" [ref=e310]
                          - cell "54" [ref=e311]
                          - cell "97.5%" [ref=e312]
                          - cell "100.0%" [ref=e313]
                    - paragraph [ref=e314]: Calibration and confidence summarize verified probabilities; they do not establish that probabilities are calibrated in future data.
              - region [ref=e315]:
                - generic [ref=e316]:
                  - generic [ref=e317]:
                    - text: RANKED PATTERNS
                    - heading "Cohort explorer" [level=2] [ref=e318]
                  - generic [ref=e319]: Observed associations
                - paragraph [ref=e320]: Intervals and Holm-adjusted tests are shown where supported. Small or exploratory cohorts are labeled; ranking is not a causal or repair recommendation.
                - table [ref=e322]:
                  - rowgroup [ref=e323]:
                    - row [ref=e324]:
                      - columnheader "Observed pattern" [ref=e325]
                      - columnheader "Metric" [ref=e326]
                      - columnheader "Support" [ref=e327]
                      - columnheader "Cohort" [ref=e328]
                      - columnheader "Complement" [ref=e329]
                      - columnheader "Difference · 95% interval" [ref=e330]
                      - columnheader "Evidence status" [ref=e331]
                  - rowgroup [ref=e332]:
                    - row [ref=e333]:
                      - 'cell "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim." [ref=e334]':
                        - button "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no" [ref=e335] [cursor=pointer]
                        - generic [ref=e336]: "first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=e337]
                      - cell "3 · 3.1%" [ref=e338]
                      - cell "33.3%" [ref=e339]
                      - cell "95.7%" [ref=e340]
                      - cell "0.624 · [0.154, 0.898]" [ref=e341]
                      - cell "insufficient support exploratory association" [ref=e342]:
                        - generic [ref=e343]: insufficient support
                        - generic [ref=e344]: exploratory association
                    - row [ref=e345]:
                      - 'cell "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim." [ref=e346]':
                        - button "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes" [active] [pressed] [ref=e347] [cursor=pointer]
                        - generic [ref=e348]: "second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=e349]
                      - cell "2 · 2.1%" [ref=e350]
                      - cell "50.0%" [ref=e351]
                      - cell "95.5%" [ref=e352]
                      - cell "0.455 · [0.035, 0.861]" [ref=e353]
                      - cell "insufficient support exploratory association" [ref=e354]:
                        - generic [ref=e355]: insufficient support
                        - generic [ref=e356]: exploratory association
                    - row [ref=e357]:
                      - 'cell "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim." [ref=e358]':
                        - button "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes" [ref=e359] [cursor=pointer]
                        - generic [ref=e360]: "first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=e361]
                      - cell "7 · 7.3%" [ref=e362]
                      - cell "71.4%" [ref=e363]
                      - cell "97.4%" [ref=e364]
                      - cell "0.260 · [0.031, 0.616]" [ref=e365]
                      - cell "insufficient support exploratory association" [ref=e366]:
                        - generic [ref=e367]: insufficient support
                        - generic [ref=e368]: exploratory association
                    - row [ref=e369]:
                      - 'cell "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim." [ref=e370]':
                        - button "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no" [ref=e371] [cursor=pointer]
                        - generic [ref=e372]: "first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=e373]
                      - cell "4 · 4.2%" [ref=e374]
                      - cell "75.0%" [ref=e375]
                      - cell "93.5%" [ref=e376]
                      - cell "0.185 · [-0.047, 0.636]" [ref=e377]
                      - cell "insufficient support exploratory association" [ref=e378]:
                        - generic [ref=e379]: insufficient support
                        - generic [ref=e380]: exploratory association
                    - row [ref=e381]:
                      - 'cell "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim." [ref=e382]':
                        - button "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no" [ref=e383] [cursor=pointer]
                        - generic [ref=e384]: "second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=e385]
                      - cell "13 · 13.5%" [ref=e386]
                      - cell "84.6%" [ref=e387]
                      - cell "94.6%" [ref=e388]
                      - cell "0.100 · [-0.066, 0.371]" [ref=e389]
                      - cell "exploratory low expected count exploratory association" [ref=e390]:
                        - generic [ref=e391]: exploratory low expected count
                        - generic [ref=e392]: exploratory association
              - region [ref=e393]:
                - generic [ref=e394]:
                  - generic [ref=e395]:
                    - text: VERIFIED ROW REFERENCES
                    - heading "Failure inspector" [level=2] [ref=e396]
                  - generic [ref=e397]: No raw feature values copied
                - paragraph [ref=e398]: These are references to verified held-out rows. Feature values are not copied into the report; open the authorized source dataset to inspect the row.
                - paragraph [ref=e399]:
                  - text: "Selected pattern:"
                  - strong [ref=e400]: second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes
                - table [ref=e402]:
                  - rowgroup [ref=e403]:
                    - row [ref=e404]:
                      - columnheader "Evaluation row" [ref=e405]
                      - columnheader "Source row" [ref=e406]
                      - columnheader "Actual" [ref=e407]
                      - columnheader "Predicted" [ref=e408]
                      - columnheader "Confidence" [ref=e409]
                      - columnheader "Absolute error" [ref=e410]
                      - columnheader "Why included" [ref=e411]
                  - rowgroup [ref=e412]:
                    - row [ref=e413]:
                      - cell [ref=e414]:
                        - code [ref=e415]: "82"
                      - cell [ref=e416]:
                        - code [ref=e417]: "404"
                      - cell "yes" [ref=e418]
                      - cell "no" [ref=e419]
                      - cell "64.4%" [ref=e420]
                      - cell "—" [ref=e421]
                      - cell "high confidence misclassification" [ref=e422]
              - region [ref=e423]:
                - generic [ref=e424]:
                  - generic [ref=e425]:
                    - text: EVIDENCE BINDING
                    - heading "Provenance and verification" [level=2] [ref=e426]
                  - generic [ref=e427]: Verified
                - generic [ref=e428]:
                  - generic [ref=e429]:
                    - generic [ref=e430]: Experiment
                    - code [ref=e431]: EXP-2026-00001
                  - generic [ref=e432]:
                    - generic [ref=e433]: Fitted estimator
                    - code [ref=e434]: sklearn.linear_model._logistic.LogisticRegression
                  - generic [ref=e435]:
                    - generic [ref=e436]: Approved candidate
                    - code [ref=e437]: logistic
                  - generic [ref=e438]:
                    - generic [ref=e439]: Task
                    - code [ref=e440]: binary classification
                  - generic [ref=e441]:
                    - generic [ref=e442]: Evaluation partition
                    - code [ref=e443]: validation
                  - generic [ref=e444]:
                    - generic [ref=e445]: Training mode
                    - code [ref=e446]: IN_MEMORY
                  - generic [ref=e447]:
                    - generic [ref=e448]: Dataset SHA-256
                    - code [ref=e449]: 00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99
                  - generic [ref=e450]:
                    - generic [ref=e451]: Schema SHA-256
                    - code [ref=e452]: dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d
                  - generic [ref=e453]:
                    - generic [ref=e454]: Approved plan SHA-256
                    - code [ref=e455]: 8b3239d9124d5f7233c53e74270fbf928e4850ed363252f6d392eb92dfc04dfe
                  - generic [ref=e456]:
                    - generic [ref=e457]: Model SHA-256
                    - code [ref=e458]: ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60
                  - generic [ref=e459]:
                    - generic [ref=e460]: Generated source SHA-256
                    - code [ref=e461]: b44acf9ae77d08508f64e47ad1a10014679ff97dfdef275575db6ab693616d21
                  - generic [ref=e462]:
                    - generic [ref=e463]: Split assignment SHA-256
                    - code [ref=e464]: be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732
                  - generic [ref=e465]:
                    - generic [ref=e466]: Prediction SHA-256
                    - code [ref=e467]: d58f7818c990677c124677b8441615c57d67835e56cdeac534ce02b94a24881f
                  - generic [ref=e468]:
                    - generic [ref=e469]: Package manifest SHA-256
                    - code [ref=e470]: 68a69f2b1794b3573fc4fe10c10d65a9a6438ae1e5440e6fbc2e4e6bb9575161
                  - generic [ref=e471]:
                    - generic [ref=e472]: F1-B report SHA-256
                    - code [ref=e473]: 0cce7b5856d1ef084fd25b7c2903eb19ea4d924457cd816307b41ff64ecc0c72
                  - paragraph [ref=e474]:
                    - text: "Verification status:"
                    - strong [ref=e475]: Verified held-out evidence
                    - text: . Engine glassbox.failure-analysis/1. Report content hash is checked by the API before it is returned.
                - group [ref=e476]:
                  - generic "Analysis limitations and coverage" [ref=e477] [cursor=pointer]
  - region "Notifications alt+T"
```

# Test source

```ts
  246 |   await expect(page.getByRole("button", { name: "Analyze verified predictions" })).toBeVisible();
  247 |   await page.getByRole("button", { name: "Analyze verified predictions" }).click();
  248 | 
  249 |   await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  250 |   await expect(page.getByRole("heading", { name: "Cohort explorer" })).toBeVisible();
  251 |   await expect(page.getByRole("heading", { name: "Failure inspector" })).toBeVisible();
  252 |   await expect(page.getByRole("heading", { name: "Provenance and verification" })).toBeVisible();
  253 |   const inspector = page.getByRole("region", { name: "Failure inspector" });
  254 |   const expectLinkedRows = async (findingIndex: number) => {
  255 |     for (const example of linkedExamples(findingIndex)) {
  256 |       const row = inspector.getByRole("row").filter({ hasText: String(example.source_row_id) });
  257 |       await expect(row).toHaveCount(1);
  258 |       await expect(row).toContainText(String(example.evaluation_position));
  259 |       await expect(row).toContainText(String(example.actual));
  260 |       await expect(row).toContainText(String(example.predicted));
  261 |     }
  262 |   };
  263 |   await expectLinkedRows(0);
  264 |   const cohortButtons = page.getByRole("region", { name: "Cohort explorer" }).getByRole("button");
  265 |   if (report.cohort_findings.length > 1) {
  266 |     await cohortButtons.nth(1).click();
  267 |     await expect(cohortButtons.nth(1)).toHaveAttribute("aria-pressed", "true");
  268 |     await expectLinkedRows(1);
  269 |   }
  270 |   await expect(page.getByText("customerEmail", { exact: true })).toHaveCount(0);
  271 |   await expect(page.getByText(/do not show that a feature caused an error/)).toBeVisible();
  272 |   expect(api.getSubmitted()).toMatchObject({
  273 |     training_job_id: trainingJobId,
  274 |     selected_features: expectedFeatures,
  275 |     controls: { max_findings: 20, max_pairwise_intersections: 0 },
  276 |   });
  277 | 
  278 |   for (const width of [375, 768, 1280, 1536]) {
  279 |     await page.setViewportSize({ width, height: 1000 });
  280 |     await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  281 |     const layout = await page.evaluate(() => ({
  282 |       viewportWidth: window.innerWidth,
  283 |       documentWidth: document.documentElement.scrollWidth,
  284 |       bodyWidth: document.body.scrollWidth,
  285 |       documentClientWidth: document.documentElement.clientWidth,
  286 |       controlGrids: [...document.querySelectorAll<HTMLElement>(".failure-control-grid")].map((element) => {
  287 |         const rect = element.getBoundingClientRect();
  288 |         const style = getComputedStyle(element);
  289 |         return {
  290 |           left: Math.round(rect.left),
  291 |           right: Math.round(rect.right),
  292 |           width: Math.round(rect.width),
  293 |           scrollWidth: element.scrollWidth,
  294 |           gridTemplateColumns: style.gridTemplateColumns,
  295 |           fields: [...element.querySelectorAll<HTMLElement>(".failure-control-field")].map((field) => {
  296 |             const fieldRect = field.getBoundingClientRect();
  297 |             return {
  298 |               left: Math.round(fieldRect.left),
  299 |               right: Math.round(fieldRect.right),
  300 |               width: Math.round(fieldRect.width),
  301 |               minWidth: getComputedStyle(field).minWidth,
  302 |             };
  303 |           }),
  304 |         };
  305 |       }),
  306 |       overflow: [...document.querySelectorAll<HTMLElement>("body *")]
  307 |         .map((element) => {
  308 |           const rect = element.getBoundingClientRect();
  309 |           return {
  310 |             tag: element.tagName,
  311 |             className: typeof element.className === "string" ? element.className : "",
  312 |             left: Math.round(rect.left),
  313 |             right: Math.round(rect.right),
  314 |             clientWidth: element.clientWidth,
  315 |             scrollWidth: element.scrollWidth,
  316 |           };
  317 |         })
  318 |         .filter((element) => element.right > window.innerWidth + 1)
  319 |         .sort((left, right) => right.right - left.right)
  320 |         .slice(0, 8),
  321 |       cohortTableAncestors: (() => {
  322 |         const table = document.querySelector<HTMLElement>(".failure-cohort-table");
  323 |         const ancestors: Array<Record<string, string | number>> = [];
  324 |         let element = table;
  325 |         while (element) {
  326 |           const rect = element.getBoundingClientRect();
  327 |           const style = getComputedStyle(element);
  328 |           ancestors.push({
  329 |             tag: element.tagName,
  330 |             className: typeof element.className === "string" ? element.className : "",
  331 |             left: Math.round(rect.left),
  332 |             right: Math.round(rect.right),
  333 |             width: Math.round(rect.width),
  334 |             clientWidth: element.clientWidth,
  335 |             scrollWidth: element.scrollWidth,
  336 |             minWidth: style.minWidth,
  337 |             overflowX: style.overflowX,
  338 |             display: style.display,
  339 |             gridTemplateColumns: style.gridTemplateColumns,
  340 |           });
  341 |           element = element.parentElement;
  342 |         }
  343 |         return ancestors;
  344 |       })(),
  345 |     }));
> 346 |     expect(layout.documentWidth, JSON.stringify(layout)).toBeLessThanOrEqual(layout.viewportWidth + 1);
      |                                                          ^ Error: {"viewportWidth":375,"documentWidth":597,"bodyWidth":597,"documentClientWidth":375,"controlGrids":[{"left":204,"right":342,"width":138,"scrollWidth":322,"gridTemplateColumns":"155px 155px","fields":[{"left":204,"right":359,"width":155,"minWidth":"155px"},{"left":371,"right":526,"width":155,"minWidth":"155px"},{"left":204,"right":359,"width":155,"minWidth":"155px"}]}],"overflow":[{"tag":"TABLE","className":"failure-cohort-table","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"THEAD","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TH","className":"","left":838,"right":1016,"clientWidth":178,"scrollWidth":178},{"tag":"TBODY","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"","left":204,"right":1016,"clientWidth":812,"scrollWidth":812},{"tag":"TD","className":"","left":838,"right":1016,"clientWidth":178,"scrollWidth":178},{"tag":"TR","className":"is-selected","left":204,"right":1016,"clientWidth":812,"scrollWidth":812}],"cohortTableAncestors":[{"tag":"TABLE","className":"failure-cohort-table","left":204,"right":1016,"width":812,"clientWidth":812,"scrollWidth":812,"minWidth":"0px","overflowX":"visible","display":"table","gridTemplateColumns":"none"},{"tag":"DIV","className":"failure-table-scroll","left":204,"right":383,"width":179,"clientWidth":179,"scrollWidth":812,"minWidth":"auto","overflowX":"auto","display":"block","gridTemplateColumns":"none"},{"tag":"SECTION","className":"failure-report-section","left":189,"right":357,"width":168,"clientWidth":166,"scrollWidth":253,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"178.969px"},{"tag":"DIV","className":"failure-lab","left":189,"right":357,"width":168,"clientWidth":168,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"167.719px"},{"tag":"DIV","className":"tabs-content mt-4 focus-visible:outline-none","left":189,"right":357,"width":168,"clientWidth":168,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"experiment-tabs","left":189,"right":357,"width":168,"clientWidth":168,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"MAIN","className":"main-content","left":171,"right":375,"width":204,"clientWidth":204,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"workspace","left":171,"right":375,"width":204,"clientWidth":204,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"app-frame","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"BODY","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"320px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"HTML","className":"dark","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":597,"minWidth":"0px","overflowX":"clip","display":"block","gridTemplateColumns":"none"}]}
  347 |     await page.screenshot({
  348 |       path: testInfo.outputPath(`failure-lab-${width}.png`),
  349 |       fullPage: true,
  350 |     });
  351 |   }
  352 |   expect(browserErrors).toEqual([]);
  353 | });
  354 | 
```