import sys,json,difflib,os
a,b=sys.argv[1:3]; A=json.load(open(a)); B=json.load(open(b)); d=[f for f in A if A[f]!=B[f]]
print(f'##### {a} -> {b}: {len(A)} programs, {len(d)} differ')
for f in d:
    x,y=[open(f'{p}.d/'+f.replace("/","__")).read().splitlines() for p in (a,b)]
    print('===',f,A[f][0],B[f][0]); print('\n'.join(l[:260] for l in list(difflib.unified_diff(x,y,lineterm='',n=0))[2:16]))
