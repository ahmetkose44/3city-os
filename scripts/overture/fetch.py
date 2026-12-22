import pyarrow.fs as pf, pyarrow.parquet as pq, pyarrow.compute as pc, sys, json
s3=pf.S3FileSystem(anonymous=True,region='us-west-2')
res=json.load(open(sys.argv[1])); bb=[float(x) for x in sys.argv[2].split(',')]; out=sys.argv[3]; cols=sys.argv[4].split(',')
tabs=[]
import pyarrow as pa
for p,hits in res:
    f=pq.ParquetFile(p,filesystem=s3)
    t=f.read_row_groups(hits,columns=cols+['bbox'])
    b=t.column('bbox')
    m=pc.and_(pc.and_(pc.less_equal(pc.struct_field(b,'xmin'),bb[2]),pc.greater_equal(pc.struct_field(b,'xmax'),bb[0])),pc.and_(pc.less_equal(pc.struct_field(b,'ymin'),bb[3]),pc.greater_equal(pc.struct_field(b,'ymax'),bb[1])))
    tabs.append(t.filter(m))
t=pa.concat_tables(tabs); pq.write_table(t,out); print(t.num_rows)
