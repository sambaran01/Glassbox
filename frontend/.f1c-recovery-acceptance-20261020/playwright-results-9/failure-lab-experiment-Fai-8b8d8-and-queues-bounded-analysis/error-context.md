# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: failure-lab.spec.ts >> experiment Failure Lab presents a verified report and queues bounded analysis
- Location: e2e\failure-lab.spec.ts:222:1

# Error details

```
Error: {"viewportWidth":375,"documentWidth":425,"bodyWidth":425,"documentClientWidth":375,"controlGrids":[{"left":33,"right":342,"width":309,"scrollWidth":309,"gridTemplateColumns":"309px","fields":[{"left":33,"right":342,"width":309,"minWidth":"0px"},{"left":33,"right":342,"width":309,"minWidth":"0px"},{"left":33,"right":342,"width":309,"minWidth":"0px"}]}],"failureLabOverflow":[{"tag":"SECTION","className":"failure-report-section","text":"HELD-OUT PERFORMANCE\nFailure overview\nBINARY CLASSIFICATION\nHeld-out r","left":18,"right":357,"width":339,"clientWidth":337,"scrollWidth":406,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-overview-grid","text":"Confusion and class performance\nRows are actual labels; columns are pr","left":33,"right":342,"width":309,"clientWidth":309,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"SECTION","className":"","text":"Confusion and class performance\nRows are actual labels; columns are pr","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"H3","className":"","text":"Confusion and class performance","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"SECTION","className":"","text":"Confidence and calibration\nHigh-confidence errors\n0\nHigh-confidence th","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"H3","className":"","text":"Confidence and calibration","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-metric-grid failure-metric-grid-compact","text":"High-confidence errors\n0\nHigh-confidence threshold\n90.0%\nBrier score\n0","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-mini-metric","text":"High-confidence threshold\n90.0%","left":234,"right":425,"width":192,"clientWidth":190,"scrollWidth":190,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"SPAN","className":"","text":"High-confidence threshold","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"STRONG","className":"","text":"90.0%","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-mini-metric","text":"Expected calibration error\n0.0601","left":234,"right":425,"width":192,"clientWidth":190,"scrollWidth":190,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"SPAN","className":"","text":"Expected calibration error","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"STRONG","className":"","text":"0.0601","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"P","className":"failure-note","text":"Calibration and confidence summarize verified probabilities; they do n","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"CODE","className":"","text":"00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"8b3239d9124d5f7233c53e74270fbf928e4850ed363252f6d392eb92dfc04dfe","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"b44acf9ae77d08508f64e47ad1a10014679ff97dfdef275575db6ab693616d21","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"}],"overflow":[{"tag":"TABLE","className":"failure-cohort-table","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"THEAD","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TH","className":"","left":667,"right":845,"clientWidth":178,"scrollWidth":178},{"tag":"TBODY","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"is-selected","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TD","className":"","left":667,"right":845,"clientWidth":178,"scrollWidth":178},{"tag":"TR","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812}],"cohortTableAncestors":[{"tag":"TABLE","className":"failure-cohort-table","left":33,"right":845,"width":812,"clientWidth":812,"scrollWidth":812,"minWidth":"0px","overflowX":"visible","display":"table","gridTemplateColumns":"none"},{"tag":"DIV","className":"failure-table-scroll","left":33,"right":342,"width":309,"clientWidth":309,"scrollWidth":812,"minWidth":"0px","overflowX":"auto","display":"block","gridTemplateColumns":"none"},{"tag":"SECTION","className":"failure-report-section","left":18,"right":357,"width":339,"clientWidth":337,"scrollWidth":337,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"309px"},{"tag":"DIV","className":"failure-lab","left":18,"right":357,"width":339,"clientWidth":339,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"339px"},{"tag":"DIV","className":"tabs-content mt-4 focus-visible:outline-none","left":18,"right":357,"width":339,"clientWidth":339,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"experiment-tabs","left":18,"right":357,"width":339,"clientWidth":339,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"MAIN","className":"main-content","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"workspace","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"app-frame","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"BODY","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"320px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"HTML","className":"dark","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"clip","display":"block","gridTemplateColumns":"none"}]}

expect(received).toBeLessThanOrEqual(expected)

Expected: <= 376
Received:    425
```

# Page snapshot

```yaml
- generic [ref=f1e2]:
  - link "Skip to content" [ref=f1e3] [cursor=pointer]:
    - /url: "#main-content"
  - generic [ref=f1e4]:
    - complementary "Workspace navigation" [ref=f1e5]:
      - link "Glassbox workspace overview" [ref=f1e6] [cursor=pointer]:
        - /url: /workspace
        - img "Glassbox" [ref=f1e8]
        - strong [ref=f1e10]: GLASSBOX
      - link "New Project" [ref=f1e11] [cursor=pointer]:
        - /url: /projects
      - generic [ref=f1e15]: WORKSPACE
      - navigation "Main navigation" [ref=f1e16]:
        - link "Datasets" [ref=f1e17] [cursor=pointer]:
          - /url: /datasets
        - link "Experiments" [ref=f1e21] [cursor=pointer]:
          - /url: /experiments
        - link "Model Registry" [ref=f1e25] [cursor=pointer]:
          - /url: /models
        - link "Reports" [ref=f1e29] [cursor=pointer]:
          - /url: /reports
      - generic [ref=f1e33]: EXECUTION
      - navigation "Execution navigation" [ref=f1e34]:
        - link "Jobs" [ref=f1e35] [cursor=pointer]:
          - /url: /jobs
        - link "Predictions" [ref=f1e39] [cursor=pointer]:
          - /url: /predictions
      - generic [ref=f1e43]:
        - link "Settings" [ref=f1e44] [cursor=pointer]:
          - /url: /settings
        - link "Documentation" [ref=f1e48] [cursor=pointer]:
          - /url: /documentation
        - generic [ref=f1e52]: Local service
        - generic [ref=f1e54]: M6 · service preview
        - generic [ref=f1e55]:
          - text: Uicons by
          - link "Flaticon" [ref=f1e56] [cursor=pointer]:
            - /url: https://www.flaticon.com/uicons
          - text: ·
          - link "About Glassbox" [ref=f1e57] [cursor=pointer]:
            - /url: /welcome
    - generic [ref=f1e58]:
      - banner [ref=f1e59]:
        - generic [ref=f1e60]:
          - button "Open navigation" [ref=f1e61] [cursor=pointer]
          - navigation "Breadcrumb" [ref=f1e64]:
            - list [ref=f1e65]:
              - listitem [ref=f1e66]:
                - link "Workspace" [ref=f1e67] [cursor=pointer]:
                  - /url: /workspace
              - listitem [ref=f1e68]:
                - link "Experiments" [ref=f1e71] [cursor=pointer]:
                  - /url: /experiments
              - listitem [ref=f1e72]:
                - generic [ref=f1e75]: EXP-2026-0…
        - generic [ref=f1e76]:
          - button "Search datasets, experiments, and jobs" [ref=f1e77] [cursor=pointer]
          - button "Switch to light mode" [pressed] [ref=f1e80] [cursor=pointer]
      - main [ref=f1e83]:
        - generic [ref=f1e84]:
          - generic [ref=f1e85]:
            - generic [ref=f1e86]: EXPERIMENT WORKSPACE
            - heading "EXP-2026-00001" [level=1] [ref=f1e87]
            - paragraph [ref=f1e88]: synthetic-acceptance.parquet · Binary Classification · seed 42
          - generic [ref=f1e89]:
            - link "Open dataset & EDA" [ref=f1e90] [cursor=pointer]:
              - /url: /datasets/4444444444444444444444444444444444444444444444444444444444444444
            - link "All experiments" [ref=f1e91] [cursor=pointer]:
              - /url: /experiments
        - generic "Recorded experiment provenance" [ref=f1e92]:
          - generic [ref=f1e95]:
            - strong [ref=f1e96]: Dataset registered
            - generic [ref=f1e97]: Oct 20, 2026, 3:30 PM
          - generic [ref=f1e100]:
            - strong [ref=f1e101]: Experiment record
            - generic [ref=f1e102]: Oct 20, 2026, 3:30 PM · Succeeded
          - generic [ref=f1e105]:
            - strong [ref=f1e106]: Training execution
            - generic [ref=f1e107]:
              - link "aaaaaaaaaaaa…" [ref=f1e108] [cursor=pointer]:
                - /url: /jobs/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
              - text: · Succeeded · Oct 20, 2026, 3:30 PM
          - paragraph [ref=f1e109]: This view shows durable dataset, experiment, and training job records. The queue stores the latest progress snapshot, not a complete historical event log; stages without persisted events are not reconstructed here.
        - generic "Experiment sections" [ref=f1e110]:
          - tablist [ref=f1e111]:
            - tab "Overview" [ref=f1e112]
            - tab "Data & EDA" [ref=f1e113]
            - tab "Decisions" [ref=f1e114]
            - tab "Features" [ref=f1e115]
            - tab "Training" [ref=f1e116]
            - tab "Evaluation" [ref=f1e117]
            - tab "Diagnostics" [ref=f1e118]
            - tab "Failure Lab" [selected] [ref=f1e119]
            - tab "Artifacts" [ref=f1e120]
            - tab "History" [ref=f1e121]
          - tabpanel "Failure Lab" [ref=f1e122]:
            - generic [ref=f1e123]:
              - region [ref=f1e124]:
                - generic [ref=f1e125]:
                  - generic [ref=f1e126]:
                    - text: VERIFIED PREDICTIONS
                    - heading "Choose evidence and bounded controls" [level=2] [ref=f1e127]
                    - paragraph [ref=f1e128]: Analysis uses the recorded validation predictions. It does not retrain the model or modify its package.
                  - generic [ref=f1e129]:
                    - generic [ref=f1e130]: Training evidence
                    - combobox "Training evidence" [ref=f1e131]:
                      - option "aaaaaaaaaaaa… · 10/20/2026, 3:30:00 PM" [selected]
                - status [ref=f1e132]:
                  - strong [ref=f1e133]: Server eligibility policy glassbox.failure-feature-eligibility/1
                  - generic [ref=f1e134]: 2 feature(s) approved for cohort search; 5 plan feature(s) withheld by plan exclusions and server safety rules. Browser exclusions can only narrow eligibility.
                - group [ref=f1e135]:
                  - generic "Eligible feature selection 2 selected · maximum 30" [ref=f1e136] [cursor=pointer]:
                    - text: Eligible feature selection
                    - generic [ref=f1e137]: 2 selected · maximum 30
                  - generic [ref=f1e138]:
                    - generic [ref=f1e139]:
                      - checkbox "first" [checked] [ref=f1e140]
                      - generic [ref=f1e141]: first
                    - generic [ref=f1e142]:
                      - checkbox "second" [checked] [ref=f1e143]
                      - generic [ref=f1e144]: second
                - generic [ref=f1e145]:
                  - generic [ref=f1e146]:
                    - generic [ref=f1e147]: Minimum cohort rows
                    - spinbutton "Minimum cohort rows" [ref=f1e148]: "30"
                  - generic [ref=f1e149]:
                    - generic [ref=f1e150]: Maximum findings
                    - spinbutton "Maximum findings" [ref=f1e151]: "20"
                  - generic [ref=f1e152]:
                    - generic [ref=f1e153]: High-confidence threshold
                    - spinbutton "High-confidence threshold" [ref=f1e154]: "0.9"
                  - generic [ref=f1e155]:
                    - checkbox "Evaluate bounded two-feature intersections (maximum 100)" [ref=f1e156]
                    - generic [ref=f1e157]: Evaluate bounded two-feature intersections (maximum 100)
                  - button "Analyze verified predictions" [ref=f1e158] [cursor=pointer]
              - generic [ref=f1e160]:
                - generic [ref=f1e161]: SUCCEEDED
                - generic [ref=f1e163]: Analysis uses the bounded worker; intermediate progress is not fabricated.
              - generic [ref=f1e164]:
                - strong [ref=f1e165]: Observed errors, not causes
                - paragraph [ref=f1e166]: Cohorts describe measured associations in this held-out validation sample. They do not show that a feature caused an error. The validation partition may have informed approved threshold selection or early stopping; it is not the final test lockbox.
              - region [ref=f1e167]:
                - generic [ref=f1e168]:
                  - generic [ref=f1e169]:
                    - text: HELD-OUT PERFORMANCE
                    - heading "Failure overview" [level=2] [ref=f1e170]
                  - generic [ref=f1e171]: binary classification
                - generic [ref=f1e172]:
                  - generic [ref=f1e173]:
                    - generic [ref=f1e174]: Held-out rows
                    - strong [ref=f1e175]: "96"
                  - generic [ref=f1e176]:
                    - generic [ref=f1e177]: Accuracy
                    - strong [ref=f1e178]: 92.7%
                  - generic [ref=f1e179]:
                    - generic [ref=f1e180]: Observed error rate
                    - strong [ref=f1e181]: 7.3%
                  - generic [ref=f1e182]:
                    - generic [ref=f1e183]: Observed errors
                    - strong [ref=f1e184]: "7"
                  - generic [ref=f1e185]:
                    - generic [ref=f1e186]: False positives
                    - strong [ref=f1e187]: "4"
                  - generic [ref=f1e188]:
                    - generic [ref=f1e189]: False negatives
                    - strong [ref=f1e190]: "3"
                - generic [ref=f1e191]:
                  - generic [ref=f1e192]:
                    - heading "Confusion and class performance" [level=3] [ref=f1e193]
                    - generic [ref=f1e194]:
                      - table [ref=f1e195]:
                        - caption [ref=f1e196]: Rows are actual labels; columns are predicted labels.
                        - rowgroup [ref=f1e197]:
                          - row [ref=f1e198]:
                            - columnheader "Actual ↓ / Predicted →" [ref=f1e199]
                            - columnheader "no" [ref=f1e200]
                            - columnheader "yes" [ref=f1e201]
                        - rowgroup [ref=f1e202]:
                          - row [ref=f1e203]:
                            - rowheader "no" [ref=f1e204]
                            - cell "46" [ref=f1e205]
                            - cell "4" [ref=f1e206]
                          - row [ref=f1e207]:
                            - rowheader "yes" [ref=f1e208]
                            - cell "3" [ref=f1e209]
                            - cell "43" [ref=f1e210]
                      - table [ref=f1e212]:
                        - rowgroup [ref=f1e213]:
                          - row [ref=f1e214]:
                            - columnheader "Class" [ref=f1e215]
                            - columnheader "Support" [ref=f1e216]
                            - columnheader "Precision" [ref=f1e217]
                            - columnheader "Recall" [ref=f1e218]
                            - columnheader "F1" [ref=f1e219]
                            - columnheader "Errors" [ref=f1e220]
                        - rowgroup [ref=f1e221]:
                          - row [ref=f1e222]:
                            - rowheader "no" [ref=f1e223]
                            - cell "50" [ref=f1e224]
                            - cell "93.9%" [ref=f1e225]
                            - cell "92.0%" [ref=f1e226]
                            - cell "92.9%" [ref=f1e227]
                            - cell "4" [ref=f1e228]
                          - row [ref=f1e229]:
                            - rowheader "yes" [ref=f1e230]
                            - cell "46" [ref=f1e231]
                            - cell "91.5%" [ref=f1e232]
                            - cell "93.5%" [ref=f1e233]
                            - cell "92.5%" [ref=f1e234]
                            - cell "3" [ref=f1e235]
                  - generic [ref=f1e236]:
                    - heading "Confidence and calibration" [level=3] [ref=f1e237]
                    - generic [ref=f1e238]:
                      - generic [ref=f1e239]:
                        - generic [ref=f1e240]: High-confidence errors
                        - strong [ref=f1e241]: "0"
                      - generic [ref=f1e242]:
                        - generic [ref=f1e243]: High-confidence threshold
                        - strong [ref=f1e244]: 90.0%
                      - generic [ref=f1e245]:
                        - generic [ref=f1e246]: Brier score
                        - strong [ref=f1e247]: "0.0644"
                      - generic [ref=f1e248]:
                        - generic [ref=f1e249]: Expected calibration error
                        - strong [ref=f1e250]: "0.0601"
                      - generic [ref=f1e251]:
                        - generic [ref=f1e252]: Mean true-class probability
                        - strong [ref=f1e253]: "0.8442"
                    - table [ref=f1e255]:
                      - caption [ref=f1e256]: Fixed equal-width top-label confidence bins; descriptive on this validation sample.
                      - rowgroup [ref=f1e257]:
                        - row [ref=f1e258]:
                          - columnheader "Confidence range" [ref=f1e259]
                          - columnheader "Rows" [ref=f1e260]
                          - columnheader "Mean confidence" [ref=f1e261]
                          - columnheader "Accuracy" [ref=f1e262]
                      - rowgroup [ref=f1e263]:
                        - row [ref=f1e264]:
                          - cell "0.0%–10.0%" [ref=f1e265]
                          - cell "0" [ref=f1e266]
                          - cell "—" [ref=f1e267]
                          - cell "—" [ref=f1e268]
                        - row [ref=f1e269]:
                          - cell "10.0%–20.0%" [ref=f1e270]
                          - cell "0" [ref=f1e271]
                          - cell "—" [ref=f1e272]
                          - cell "—" [ref=f1e273]
                        - row [ref=f1e274]:
                          - cell "20.0%–30.0%" [ref=f1e275]
                          - cell "0" [ref=f1e276]
                          - cell "—" [ref=f1e277]
                          - cell "—" [ref=f1e278]
                        - row [ref=f1e279]:
                          - cell "30.0%–40.0%" [ref=f1e280]
                          - cell "0" [ref=f1e281]
                          - cell "—" [ref=f1e282]
                          - cell "—" [ref=f1e283]
                        - row [ref=f1e284]:
                          - cell "40.0%–50.0%" [ref=f1e285]
                          - cell "0" [ref=f1e286]
                          - cell "—" [ref=f1e287]
                          - cell "—" [ref=f1e288]
                        - row [ref=f1e289]:
                          - cell "50.0%–60.0%" [ref=f1e290]
                          - cell "7" [ref=f1e291]
                          - cell "55.1%" [ref=f1e292]
                          - cell "85.7%" [ref=f1e293]
                        - row [ref=f1e294]:
                          - cell "60.0%–70.0%" [ref=f1e295]
                          - cell "11" [ref=f1e296]
                          - cell "65.6%" [ref=f1e297]
                          - cell "63.6%" [ref=f1e298]
                        - row [ref=f1e299]:
                          - cell "70.0%–80.0%" [ref=f1e300]
                          - cell "8" [ref=f1e301]
                          - cell "76.5%" [ref=f1e302]
                          - cell "87.5%" [ref=f1e303]
                        - row [ref=f1e304]:
                          - cell "80.0%–90.0%" [ref=f1e305]
                          - cell "16" [ref=f1e306]
                          - cell "86.2%" [ref=f1e307]
                          - cell "93.8%" [ref=f1e308]
                        - row [ref=f1e309]:
                          - cell "90.0%–100.0%" [ref=f1e310]
                          - cell "54" [ref=f1e311]
                          - cell "97.5%" [ref=f1e312]
                          - cell "100.0%" [ref=f1e313]
                    - paragraph [ref=f1e314]: Calibration and confidence summarize verified probabilities; they do not establish that probabilities are calibrated in future data.
              - region [ref=f1e315]:
                - generic [ref=f1e316]:
                  - generic [ref=f1e317]:
                    - text: RANKED PATTERNS
                    - heading "Cohort explorer" [level=2] [ref=f1e318]
                  - generic [ref=f1e319]: Observed associations
                - paragraph [ref=f1e320]: Intervals and Holm-adjusted tests are shown where supported. Small or exploratory cohorts are labeled; ranking is not a causal or repair recommendation.
                - table [ref=f1e322]:
                  - rowgroup [ref=f1e323]:
                    - row [ref=f1e324]:
                      - columnheader "Observed pattern" [ref=f1e325]
                      - columnheader "Metric" [ref=f1e326]
                      - columnheader "Support" [ref=f1e327]
                      - columnheader "Cohort" [ref=f1e328]
                      - columnheader "Complement" [ref=f1e329]
                      - columnheader "Difference · 95% interval" [ref=f1e330]
                      - columnheader "Evidence status" [ref=f1e331]
                  - rowgroup [ref=f1e332]:
                    - row [ref=f1e333]:
                      - 'cell "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim." [ref=f1e334]':
                        - button "first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no" [pressed] [ref=f1e335] [cursor=pointer]
                        - generic [ref=f1e336]: "first in [0.728097, 2.5997]; true class is \"no\": Observed class recall 0.3333 for 3 true-class rows versus 0.9574 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f1e337]
                      - cell "3 · 3.1%" [ref=f1e338]
                      - cell "33.3%" [ref=f1e339]
                      - cell "95.7%" [ref=f1e340]
                      - cell "0.624 · [0.154, 0.898]" [ref=f1e341]
                      - cell "insufficient support exploratory association" [ref=f1e342]:
                        - generic [ref=f1e343]: insufficient support
                        - generic [ref=f1e344]: exploratory association
                    - row [ref=f1e345]:
                      - 'cell "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim." [ref=f1e346]':
                        - button "second ∈ [-3.0397413452523465, -0.9217717516517153) AND actual_class = yes" [ref=f1e347] [cursor=pointer]
                        - generic [ref=f1e348]: "second in [-3.03974, -0.921772); true class is \"yes\": Observed class recall 0.5000 for 2 true-class rows versus 0.9545 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f1e349]
                      - cell "2 · 2.1%" [ref=f1e350]
                      - cell "50.0%" [ref=f1e351]
                      - cell "95.5%" [ref=f1e352]
                      - cell "0.455 · [0.035, 0.861]" [ref=f1e353]
                      - cell "insufficient support exploratory association" [ref=f1e354]:
                        - generic [ref=f1e355]: insufficient support
                        - generic [ref=f1e356]: exploratory association
                    - row [ref=f1e357]:
                      - 'cell "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim." [ref=f1e358]':
                        - button "first ∈ [-0.8933903019526453, -0.3362211792590843) AND actual_class = yes" [ref=f1e359] [cursor=pointer]
                        - generic [ref=f1e360]: "first in [-0.89339, -0.336221); true class is \"yes\": Observed class recall 0.7143 for 7 true-class rows versus 0.9744 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f1e361]
                      - cell "7 · 7.3%" [ref=f1e362]
                      - cell "71.4%" [ref=f1e363]
                      - cell "97.4%" [ref=f1e364]
                      - cell "0.260 · [0.031, 0.616]" [ref=f1e365]
                      - cell "insufficient support exploratory association" [ref=f1e366]:
                        - generic [ref=f1e367]: insufficient support
                        - generic [ref=f1e368]: exploratory association
                    - row [ref=f1e369]:
                      - 'cell "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim." [ref=f1e370]':
                        - button "first ∈ [0.3102230404668386, 0.7280966649203116) AND actual_class = no" [ref=f1e371] [cursor=pointer]
                        - generic [ref=f1e372]: "first in [0.310223, 0.728097); true class is \"no\": Observed class recall 0.7500 for 4 true-class rows versus 0.9348 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f1e373]
                      - cell "4 · 4.2%" [ref=f1e374]
                      - cell "75.0%" [ref=f1e375]
                      - cell "93.5%" [ref=f1e376]
                      - cell "0.185 · [-0.047, 0.636]" [ref=f1e377]
                      - cell "insufficient support exploratory association" [ref=f1e378]:
                        - generic [ref=f1e379]: insufficient support
                        - generic [ref=f1e380]: exploratory association
                    - row [ref=f1e381]:
                      - 'cell "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim." [ref=f1e382]':
                        - button "second ∈ [-0.9217717516517153, -0.36048414224745656) AND actual_class = no" [ref=f1e383] [cursor=pointer]
                        - generic [ref=f1e384]: "second in [-0.921772, -0.360484); true class is \"no\": Observed class recall 0.8462 for 13 true-class rows versus 0.9459 in the complement. This is an observed association, not a causal claim."
                      - cell "class recall" [ref=f1e385]
                      - cell "13 · 13.5%" [ref=f1e386]
                      - cell "84.6%" [ref=f1e387]
                      - cell "94.6%" [ref=f1e388]
                      - cell "0.100 · [-0.066, 0.371]" [ref=f1e389]
                      - cell "exploratory low expected count exploratory association" [ref=f1e390]:
                        - generic [ref=f1e391]: exploratory low expected count
                        - generic [ref=f1e392]: exploratory association
              - region [ref=f1e393]:
                - generic [ref=f1e394]:
                  - generic [ref=f1e395]:
                    - text: VERIFIED ROW REFERENCES
                    - heading "Failure inspector" [level=2] [ref=f1e396]
                  - generic [ref=f1e397]: No raw feature values copied
                - paragraph [ref=f1e398]: These are references to verified held-out rows. Feature values are not copied into the report; open the authorized source dataset to inspect the row.
                - paragraph [ref=f1e399]:
                  - text: "Selected pattern:"
                  - strong [ref=f1e400]: first ∈ [0.7280966649203116, 2.5996978097293826] AND actual_class = no
                - table [ref=f1e402]:
                  - rowgroup [ref=f1e403]:
                    - row [ref=f1e404]:
                      - columnheader "Evaluation row" [ref=f1e405]
                      - columnheader "Source row" [ref=f1e406]
                      - columnheader "Actual" [ref=f1e407]
                      - columnheader "Predicted" [ref=f1e408]
                      - columnheader "Confidence" [ref=f1e409]
                      - columnheader "Absolute error" [ref=f1e410]
                      - columnheader "Why included" [ref=f1e411]
                  - rowgroup [ref=f1e412]:
                    - row [ref=f1e413]:
                      - cell [ref=f1e414]:
                        - code [ref=f1e415]: "37"
                      - cell [ref=f1e416]:
                        - code [ref=f1e417]: "153"
                      - cell "no" [ref=f1e418]
                      - cell "yes" [ref=f1e419]
                      - cell "77.4%" [ref=f1e420]
                      - cell "—" [ref=f1e421]
                      - cell "high confidence misclassification" [ref=f1e422]
                    - row [ref=f1e423]:
                      - cell [ref=f1e424]:
                        - code [ref=f1e425]: "76"
                      - cell [ref=f1e426]:
                        - code [ref=f1e427]: "358"
                      - cell "no" [ref=f1e428]
                      - cell "yes" [ref=f1e429]
                      - cell "58.0%" [ref=f1e430]
                      - cell "—" [ref=f1e431]
                      - cell "high confidence misclassification" [ref=f1e432]
              - region [ref=f1e433]:
                - generic [ref=f1e434]:
                  - generic [ref=f1e435]:
                    - text: EVIDENCE BINDING
                    - heading "Provenance and verification" [level=2] [ref=f1e436]
                  - generic [ref=f1e437]: Verified
                - generic [ref=f1e438]:
                  - generic [ref=f1e439]:
                    - generic [ref=f1e440]: Experiment
                    - code [ref=f1e441]: EXP-2026-00001
                  - generic [ref=f1e442]:
                    - generic [ref=f1e443]: Fitted estimator
                    - code [ref=f1e444]: sklearn.linear_model._logistic.LogisticRegression
                  - generic [ref=f1e445]:
                    - generic [ref=f1e446]: Approved candidate
                    - code [ref=f1e447]: logistic
                  - generic [ref=f1e448]:
                    - generic [ref=f1e449]: Task
                    - code [ref=f1e450]: binary classification
                  - generic [ref=f1e451]:
                    - generic [ref=f1e452]: Evaluation partition
                    - code [ref=f1e453]: validation
                  - generic [ref=f1e454]:
                    - generic [ref=f1e455]: Training mode
                    - code [ref=f1e456]: IN_MEMORY
                  - generic [ref=f1e457]:
                    - generic [ref=f1e458]: Dataset SHA-256
                    - code [ref=f1e459]: 00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99
                  - generic [ref=f1e460]:
                    - generic [ref=f1e461]: Schema SHA-256
                    - code [ref=f1e462]: dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d
                  - generic [ref=f1e463]:
                    - generic [ref=f1e464]: Approved plan SHA-256
                    - code [ref=f1e465]: 8b3239d9124d5f7233c53e74270fbf928e4850ed363252f6d392eb92dfc04dfe
                  - generic [ref=f1e466]:
                    - generic [ref=f1e467]: Model SHA-256
                    - code [ref=f1e468]: ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60
                  - generic [ref=f1e469]:
                    - generic [ref=f1e470]: Generated source SHA-256
                    - code [ref=f1e471]: b44acf9ae77d08508f64e47ad1a10014679ff97dfdef275575db6ab693616d21
                  - generic [ref=f1e472]:
                    - generic [ref=f1e473]: Split assignment SHA-256
                    - code [ref=f1e474]: be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732
                  - generic [ref=f1e475]:
                    - generic [ref=f1e476]: Prediction SHA-256
                    - code [ref=f1e477]: d58f7818c990677c124677b8441615c57d67835e56cdeac534ce02b94a24881f
                  - generic [ref=f1e478]:
                    - generic [ref=f1e479]: Package manifest SHA-256
                    - code [ref=f1e480]: 68a69f2b1794b3573fc4fe10c10d65a9a6438ae1e5440e6fbc2e4e6bb9575161
                  - generic [ref=f1e481]:
                    - generic [ref=f1e482]: F1-B report SHA-256
                    - code [ref=f1e483]: 0cce7b5856d1ef084fd25b7c2903eb19ea4d924457cd816307b41ff64ecc0c72
                  - paragraph [ref=f1e484]:
                    - text: "Verification status:"
                    - strong [ref=f1e485]: Verified held-out evidence
                    - text: . Engine glassbox.failure-analysis/1. Report content hash is checked by the API before it is returned.
                - group [ref=f1e486]:
                  - generic "Analysis limitations and coverage" [ref=f1e487] [cursor=pointer]
  - region "Notifications alt+T"
```

# Test source

```ts
  273 |     training_job_id: trainingJobId,
  274 |     selected_features: expectedFeatures,
  275 |     controls: { max_findings: 20, max_pairwise_intersections: 0 },
  276 |   });
  277 | 
  278 |   for (const width of [375, 768, 1280, 1536]) {
  279 |     await page.setViewportSize({ width, height: 1000 });
  280 |     await page.goto(`/experiments/${experimentId}`);
  281 |     const viewportLabTab = page.getByRole("tab", { name: "Failure Lab" });
  282 |     await viewportLabTab.focus();
  283 |     await page.keyboard.press("Enter");
  284 |     await expect(viewportLabTab).toHaveAttribute("aria-selected", "true");
  285 |     await page.getByRole("button", { name: "Analyze verified predictions" }).click();
  286 |     await expect(page.getByRole("heading", { name: "Failure overview" })).toBeVisible();
  287 |     const layout = await page.evaluate(() => ({
  288 |       viewportWidth: window.innerWidth,
  289 |       documentWidth: document.documentElement.scrollWidth,
  290 |       bodyWidth: document.body.scrollWidth,
  291 |       documentClientWidth: document.documentElement.clientWidth,
  292 |       controlGrids: [...document.querySelectorAll<HTMLElement>(".failure-control-grid")].map((element) => {
  293 |         const rect = element.getBoundingClientRect();
  294 |         const style = getComputedStyle(element);
  295 |         return {
  296 |           left: Math.round(rect.left),
  297 |           right: Math.round(rect.right),
  298 |           width: Math.round(rect.width),
  299 |           scrollWidth: element.scrollWidth,
  300 |           gridTemplateColumns: style.gridTemplateColumns,
  301 |           fields: [...element.querySelectorAll<HTMLElement>(".failure-control-field")].map((field) => {
  302 |             const fieldRect = field.getBoundingClientRect();
  303 |             return {
  304 |               left: Math.round(fieldRect.left),
  305 |               right: Math.round(fieldRect.right),
  306 |               width: Math.round(fieldRect.width),
  307 |               minWidth: getComputedStyle(field).minWidth,
  308 |             };
  309 |           }),
  310 |         };
  311 |       }),
  312 |       failureLabOverflow: [...document.querySelectorAll<HTMLElement>(".failure-lab *")]
  313 |         .filter((element) => !element.closest(".failure-table-scroll"))
  314 |         .map((element) => {
  315 |           const rect = element.getBoundingClientRect();
  316 |           const style = getComputedStyle(element);
  317 |           return {
  318 |             tag: element.tagName,
  319 |             className: typeof element.className === "string" ? element.className : "",
  320 |             text: (element.innerText ?? "").slice(0, 70),
  321 |             left: Math.round(rect.left),
  322 |             right: Math.round(rect.right),
  323 |             width: Math.round(rect.width),
  324 |             clientWidth: element.clientWidth,
  325 |             scrollWidth: element.scrollWidth,
  326 |             minWidth: style.minWidth,
  327 |             whiteSpace: style.whiteSpace,
  328 |             overflowX: style.overflowX,
  329 |           };
  330 |         })
  331 |         .filter((element) => element.right > window.innerWidth + 1 || element.scrollWidth > element.clientWidth + 12)
  332 |         .slice(0, 20),
  333 |       overflow: [...document.querySelectorAll<HTMLElement>("body *")]
  334 |         .map((element) => {
  335 |           const rect = element.getBoundingClientRect();
  336 |           return {
  337 |             tag: element.tagName,
  338 |             className: typeof element.className === "string" ? element.className : "",
  339 |             left: Math.round(rect.left),
  340 |             right: Math.round(rect.right),
  341 |             clientWidth: element.clientWidth,
  342 |             scrollWidth: element.scrollWidth,
  343 |           };
  344 |         })
  345 |         .filter((element) => element.right > window.innerWidth + 1)
  346 |         .sort((left, right) => right.right - left.right)
  347 |         .slice(0, 8),
  348 |       cohortTableAncestors: (() => {
  349 |         const table = document.querySelector<HTMLElement>(".failure-cohort-table");
  350 |         const ancestors: Array<Record<string, string | number>> = [];
  351 |         let element = table;
  352 |         while (element) {
  353 |           const rect = element.getBoundingClientRect();
  354 |           const style = getComputedStyle(element);
  355 |           ancestors.push({
  356 |             tag: element.tagName,
  357 |             className: typeof element.className === "string" ? element.className : "",
  358 |             left: Math.round(rect.left),
  359 |             right: Math.round(rect.right),
  360 |             width: Math.round(rect.width),
  361 |             clientWidth: element.clientWidth,
  362 |             scrollWidth: element.scrollWidth,
  363 |             minWidth: style.minWidth,
  364 |             overflowX: style.overflowX,
  365 |             display: style.display,
  366 |             gridTemplateColumns: style.gridTemplateColumns,
  367 |           });
  368 |           element = element.parentElement;
  369 |         }
  370 |         return ancestors;
  371 |       })(),
  372 |     }));
> 373 |     expect(layout.documentWidth, JSON.stringify(layout)).toBeLessThanOrEqual(layout.viewportWidth + 1);
      |                                                          ^ Error: {"viewportWidth":375,"documentWidth":425,"bodyWidth":425,"documentClientWidth":375,"controlGrids":[{"left":33,"right":342,"width":309,"scrollWidth":309,"gridTemplateColumns":"309px","fields":[{"left":33,"right":342,"width":309,"minWidth":"0px"},{"left":33,"right":342,"width":309,"minWidth":"0px"},{"left":33,"right":342,"width":309,"minWidth":"0px"}]}],"failureLabOverflow":[{"tag":"SECTION","className":"failure-report-section","text":"HELD-OUT PERFORMANCE\nFailure overview\nBINARY CLASSIFICATION\nHeld-out r","left":18,"right":357,"width":339,"clientWidth":337,"scrollWidth":406,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-overview-grid","text":"Confusion and class performance\nRows are actual labels; columns are pr","left":33,"right":342,"width":309,"clientWidth":309,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"SECTION","className":"","text":"Confusion and class performance\nRows are actual labels; columns are pr","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"H3","className":"","text":"Confusion and class performance","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"SECTION","className":"","text":"Confidence and calibration\nHigh-confidence errors\n0\nHigh-confidence th","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"H3","className":"","text":"Confidence and calibration","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-metric-grid failure-metric-grid-compact","text":"High-confidence errors\n0\nHigh-confidence threshold\n90.0%\nBrier score\n0","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-mini-metric","text":"High-confidence threshold\n90.0%","left":234,"right":425,"width":192,"clientWidth":190,"scrollWidth":190,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"SPAN","className":"","text":"High-confidence threshold","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"STRONG","className":"","text":"90.0%","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"DIV","className":"failure-mini-metric","text":"Expected calibration error\n0.0601","left":234,"right":425,"width":192,"clientWidth":190,"scrollWidth":190,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"SPAN","className":"","text":"Expected calibration error","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"STRONG","className":"","text":"0.0601","left":247,"right":412,"width":166,"clientWidth":166,"scrollWidth":166,"minWidth":"auto","whiteSpace":"normal","overflowX":"visible"},{"tag":"P","className":"failure-note","text":"Calibration and confidence summarize verified probabilities; they do n","left":33,"right":425,"width":392,"clientWidth":392,"scrollWidth":392,"minWidth":"0px","whiteSpace":"normal","overflowX":"visible"},{"tag":"CODE","className":"","text":"00cb1230277d5b3aaa07cacf0d293aabd229e7bad8d042cd7195e6492b620e99","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"dba7b1095ecc242c6e73e206b8f32e1f2e371e8fe347ea78d0559ac711f0249d","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"8b3239d9124d5f7233c53e74270fbf928e4850ed363252f6d392eb92dfc04dfe","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"ca6bc6f4a731d4daf04fe080b65c559ddcacbaa2ccc893ed2f51efbabd208a60","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"b44acf9ae77d08508f64e47ad1a10014679ff97dfdef275575db6ab693616d21","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"},{"tag":"CODE","className":"","text":"be6f93d8c4a6b5568210efaaf3cbecf8fb42fd720ce0ddb13eda3e5f4a447732","left":45,"right":330,"width":285,"clientWidth":285,"scrollWidth":384,"minWidth":"auto","whiteSpace":"nowrap","overflowX":"hidden"}],"overflow":[{"tag":"TABLE","className":"failure-cohort-table","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"THEAD","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TH","className":"","left":667,"right":845,"clientWidth":178,"scrollWidth":178},{"tag":"TBODY","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TR","className":"is-selected","left":33,"right":845,"clientWidth":812,"scrollWidth":812},{"tag":"TD","className":"","left":667,"right":845,"clientWidth":178,"scrollWidth":178},{"tag":"TR","className":"","left":33,"right":845,"clientWidth":812,"scrollWidth":812}],"cohortTableAncestors":[{"tag":"TABLE","className":"failure-cohort-table","left":33,"right":845,"width":812,"clientWidth":812,"scrollWidth":812,"minWidth":"0px","overflowX":"visible","display":"table","gridTemplateColumns":"none"},{"tag":"DIV","className":"failure-table-scroll","left":33,"right":342,"width":309,"clientWidth":309,"scrollWidth":812,"minWidth":"0px","overflowX":"auto","display":"block","gridTemplateColumns":"none"},{"tag":"SECTION","className":"failure-report-section","left":18,"right":357,"width":339,"clientWidth":337,"scrollWidth":337,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"309px"},{"tag":"DIV","className":"failure-lab","left":18,"right":357,"width":339,"clientWidth":339,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"grid","gridTemplateColumns":"339px"},{"tag":"DIV","className":"tabs-content mt-4 focus-visible:outline-none","left":18,"right":357,"width":339,"clientWidth":339,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"experiment-tabs","left":18,"right":357,"width":339,"clientWidth":339,"scrollWidth":407,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"MAIN","className":"main-content","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"workspace","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"app-frame","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"DIV","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"BODY","className":"","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"320px","overflowX":"visible","display":"block","gridTemplateColumns":"none"},{"tag":"HTML","className":"dark","left":0,"right":375,"width":375,"clientWidth":375,"scrollWidth":425,"minWidth":"0px","overflowX":"clip","display":"block","gridTemplateColumns":"none"}]}
  374 |     await page.screenshot({
  375 |       path: testInfo.outputPath(`failure-lab-${width}.png`),
  376 |       fullPage: true,
  377 |     });
  378 |   }
  379 |   expect(browserErrors).toEqual([]);
  380 | });
  381 | 
```