| method                           |   accuracy |   macro_f1 |   weighted_kappa |   edge_case_accuracy |   under_classified |   over_classified |
|:---------------------------------|-----------:|-----------:|-----------------:|---------------------:|-------------------:|------------------:|
| RAIFlow                          |      1.000 |      1.000 |            1.000 |                1.000 |                  0 |                 0 |
| RAIFlow w/o Annex III exclusions |      0.967 |      0.973 |            0.935 |                0.818 |                  0 |                 2 |
| RAIFlow w/o Art. 6(3) derogation |      0.967 |      0.972 |            0.960 |                0.818 |                  0 |                 2 |
| RAIFlow w/o profiling override   |      0.983 |      0.987 |            0.969 |                0.909 |                  1 |                 0 |
| Naive checklist                  |      0.917 |      0.931 |            0.860 |                0.545 |                  0 |                 5 |
| Asset-type heuristic             |      0.850 |      0.866 |            0.876 |                0.727 |                  3 |                 6 |
