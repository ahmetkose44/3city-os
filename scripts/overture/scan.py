import pyarrow.fs as pf, pyarrow.parquet as pq, sys, json
from concurrent.futures import ThreadPoolExecutor
s3=pf.S3FileSystem(anonymous=True,region='us-west-2')
theme=sys.argv[1]; bb=[float(x) for x in sys.argv[2].split(',')]  # xmin,ymin,xmax,ymax
fs=s3.get_file_info(pf.FileSelector('overturemaps-us-west-2/release/2026-11-18.0/'+theme))
def chk(f):
    md=pq.ParquetFile(f.path,filesystem=s3).metadata
    names=[md.schema.column(i).path for i in range(md.num_columns)]
    ix={n:names.index(n) for n in ['bbox.xmin','bbox.xmax','bbox.ymin','bbox.ymax']}
    hits=[]
    for r in range(md.num_row_groups):
        rg=md.row_group(r); g=lambda n:rg.column(ix[n]).statistics
        if g('bbox.xmin').min<=bb[2] and g('bbox.xmax').max>=bb[0] and g('bbox.ymin').min<=bb[3] and g('bbox.ymax').max>=bb[1]: hits.append(r)
    return (f.path,hits) if hits else None
with ThreadPoolExecutor(32) as ex: res=[r for r in ex.map(chk,fs) if r]
print(json.dumps(res))
