# usage: corpus.py <name> <vxc> <VX_X> <out.json> <files list>: what the compiler says and emits for each program
import sys,subprocess,hashlib,json,os
from concurrent.futures import ThreadPoolExecutor
name,vxc,x,out,lst=sys.argv[1:]
env=dict(os.environ,VX_X=x,VX_NO_AST_FALLBACK='1')
def run(f):
    try:
        r=subprocess.run([vxc,f,'--action','emit-mlir'],env=env,capture_output=True,timeout=120)
        e=r.stderr.decode('utf-8','replace'); o=r.stdout.decode('utf-8','replace'); c=r.returncode
    except subprocess.TimeoutExpired: c,o,e='timeout','',''
    d=f'{sys.argv[4]}.d/'+f.replace('/','__'); os.makedirs(os.path.dirname(d),exist_ok=True)
    open(d,'w').write(f'exit {c}\n{e}\n=====\n{o}')
    return f,[c,hashlib.sha1((o+e).encode()).hexdigest()]
with ThreadPoolExecutor(4) as p: json.dump(dict(p.map(run,open(lst).read().split())),open(out,'w'))
