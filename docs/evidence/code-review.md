# Code review evidence

Written by `scripts/prove_review.py`. Don't edit by hand.

The same tests were run on the reviewed commit ("Phase 5: end-to-end tests") and on the current code.

| Finding | Test | Reviewed code | Current code |
| --- | --- | --- | --- |
| CR-01 | percent r keeps its quotes | 1 of 1 fail | 1 of 1 pass |
| CR-02 | a class attribute is not shown by python | 3 of 3 fail | 3 of 3 pass |
| CR-02 | but frameworks do show it | 0 of 1 fail | 1 of 1 pass |
| CR-03 | text set in a loop else is not certain | 1 of 1 fail | 1 of 1 pass |
| CR-04 | a variable changed in passing | 5 of 7 fail | 7 of 7 pass |
| CR-05 | string methods are really applied | 6 of 6 fail | 6 of 6 pass |
| CR-06 | page breaks do not shift line numbers | 1 of 1 fail | 1 of 1 pass |
| CR-07 | more ways to name a logger | 3 of 3 fail | 3 of 3 pass |
| CR-08 | opposite checks are not copies | 1 of 1 fail | 1 of 1 pass |
| CR-08 | the name of a builtin type explains nothing | 1 of 1 fail | 1 of 1 pass |
| CR-09 | an enormous number does not stop the scan | 1 of 1 fail | 1 of 1 pass |
| CR-10 | two programs may create the database together | 1 of 1 fail | 1 of 1 pass |
| CR-11 | a nonsense timeout is refused | 4 of 4 fail | 4 of 4 pass |
| CR-11 | an impossible path is explained | 1 of 1 fail | 1 of 1 pass |
| CR-12 | things that only look like files | 1 of 1 fail | 1 of 1 pass |
| CR-13 | a folder that cannot be opened is reported | 1 of 1 fail | 1 of 1 pass |
| CR-14 | stopping a scan does not talk about answers | 1 of 1 fail | 1 of 1 pass |
| CR-15 | a plain exclude name matches at any depth | 1 of 1 fail | 1 of 1 pass |
| CR-16 | a slow reply does not replace the view you moved to | 1 of 1 fail | 1 of 1 pass |
| CR-17 | several arguments are all shown | 1 of 1 fail | 1 of 1 pass |
| CR-18 | an if inside an exception class | 2 of 2 fail | 2 of 2 pass |
| CR-19 | setting args sets the text | 1 of 1 fail | 1 of 1 pass |
| CR-20 | parents are searched in pythons order | 1 of 2 fail | 2 of 2 pass |
| CR-21 | a class of the same name elsewhere is not ours | 1 of 1 fail | 1 of 1 pass |
| CR-22 | an error swallowed through its parent is not reported | 1 of 1 fail | 1 of 1 pass |
| CR-23 | handing on all arguments does not hide the text | 1 of 1 fail | 1 of 1 pass |
| CR-24 | the label is the name python shows | 1 of 1 fail | 1 of 1 pass |
| CR-25 | a library error without arguments may have its own text | 1 of 1 fail | 1 of 1 pass |
| CR-26 | a card is not close because it mentions an error | 1 of 1 fail | 1 of 1 pass |
| CR-26 | different messages get different suspects | 1 of 1 fail | 1 of 1 pass |
| CR-27 | a model behind an openai style server is told not to think | 1 of 1 fail | 1 of 1 pass |
| CR-27 | a model that takes no temperature can be asked | 1 of 1 fail | 1 of 1 pass |
