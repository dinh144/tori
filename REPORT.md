# N11: random requests and money steps (branch `claude/fuzz-fixes`)

In progress. `claude/train-1` is already in `main`, so the branch starts from `main` (`65270aaa`).
First finding: 207,450 random requests (seed 1001, four roles) gave no 500, no broken answer and no leak between roles.
But most ids in them did not exist, so I now give the fuzz real ids and run it again.
