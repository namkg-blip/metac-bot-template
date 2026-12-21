# Gate vs no-gate comparison

Resolved questions forecast by both bots: 70

## all
- spot baseline score (primary metric): n=70, mean(gated - ungated) = +2.85, 95% CI [-0.83, +6.62], gated better on 29, worse on 21
- spot peer score (asymmetric, for reference): n=70, mean(gated - ungated) = +2.61, 95% CI [-0.42, +5.80], gated better on 30, worse on 22
- local log score (binary/MC): n=37, mean(gated - ungated) = +4.69, 95% CI [-1.14, +10.86], gated better on 18, worse on 12

## gate intervened
- spot baseline score (primary metric): n=47, mean(gated - ungated) = +4.06, 95% CI [-0.17, +8.31], gated better on 21, worse on 10
- spot peer score (asymmetric, for reference): n=47, mean(gated - ungated) = +3.91, 95% CI [+0.42, +7.45], gated better on 22, worse on 11
- local log score (binary/MC): n=24, mean(gated - ungated) = +4.61, 95% CI [-2.72, +12.26], gated better on 12, worse on 7

## gate did not intervene
- spot baseline score (primary metric): n=23, mean(gated - ungated) = +0.37, 95% CI [-5.91, +7.64], gated better on 8, worse on 11
- spot peer score (asymmetric, for reference): n=23, mean(gated - ungated) = -0.04, 95% CI [-5.36, +5.73], gated better on 8, worse on 11
- local log score (binary/MC): n=13, mean(gated - ungated) = +4.83, 95% CI [-3.95, +15.85], gated better on 6, worse on 5

Pairs left out because the two bots used different models: 0
Positive mean = the gate helped. A CI that crosses 0 means no clear difference yet.
