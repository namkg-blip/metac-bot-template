# Gate vs no-gate comparison

Resolved questions forecast by both bots: 62

## all
- spot baseline score (primary metric): n=62, mean(gated - ungated) = +3.19, 95% CI [-0.80, +7.30], gated better on 26, worse on 17
- spot peer score (asymmetric, for reference): n=62, mean(gated - ungated) = +3.10, 95% CI [-0.12, +6.46], gated better on 27, worse on 18
- local log score (binary/MC): n=32, mean(gated - ungated) = +4.76, 95% CI [-1.77, +11.77], gated better on 15, worse on 10

## gate intervened
- spot baseline score (primary metric): n=45, mean(gated - ungated) = +3.54, 95% CI [-0.69, +7.92], gated better on 19, worse on 10
- spot peer score (asymmetric, for reference): n=45, mean(gated - ungated) = +3.61, 95% CI [+0.00, +7.28], gated better on 20, worse on 11
- local log score (binary/MC): n=22, mean(gated - ungated) = +3.61, 95% CI [-4.25, +11.68], gated better on 10, worse on 7

## gate did not intervene
- spot baseline score (primary metric): n=17, mean(gated - ungated) = +2.26, 95% CI [-5.86, +11.57], gated better on 7, worse on 7
- spot peer score (asymmetric, for reference): n=17, mean(gated - ungated) = +1.75, 95% CI [-5.19, +8.98], gated better on 7, worse on 7
- local log score (binary/MC): n=10, mean(gated - ungated) = +7.30, 95% CI [-3.56, +20.81], gated better on 5, worse on 3

Pairs left out because the two bots used different models: 0
Positive mean = the gate helped. A CI that crosses 0 means no clear difference yet.
