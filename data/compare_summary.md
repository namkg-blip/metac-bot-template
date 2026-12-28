# Gate vs no-gate comparison

Resolved questions forecast by both bots: 141

## all
- spot baseline score (primary metric): n=141, mean(gated - ungated) = +2.16, 95% CI [+0.02, +4.43], gated better on 57, worse on 44
- spot peer score (asymmetric, for reference): n=141, mean(gated - ungated) = +2.18, 95% CI [+0.30, +4.14], gated better on 59, worse on 45
- local log score (binary/MC): n=76, mean(gated - ungated) = +2.29, 95% CI [-1.07, +5.77], gated better on 31, worse on 29

## gate intervened
- spot baseline score (primary metric): n=70, mean(gated - ungated) = +3.40, 95% CI [+0.35, +6.57], gated better on 30, worse on 18
- spot peer score (asymmetric, for reference): n=70, mean(gated - ungated) = +3.11, 95% CI [+0.65, +5.76], gated better on 31, worse on 19
- local log score (binary/MC): n=41, mean(gated - ungated) = +3.37, 95% CI [-1.41, +8.43], gated better on 19, worse on 14

## gate did not intervene
- spot baseline score (primary metric): n=71, mean(gated - ungated) = +0.94, 95% CI [-2.06, +4.07], gated better on 27, worse on 26
- spot peer score (asymmetric, for reference): n=71, mean(gated - ungated) = +1.26, 95% CI [-1.53, +4.20], gated better on 28, worse on 26
- local log score (binary/MC): n=35, mean(gated - ungated) = +1.02, 95% CI [-3.24, +5.88], gated better on 12, worse on 15

Pairs left out because the two bots used different models: 0
Positive mean = the gate helped. A CI that crosses 0 means no clear difference yet.
