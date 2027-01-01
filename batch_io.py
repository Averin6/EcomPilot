import base64,csv,io,json,re,zipfile
COLUMNS={'sku':'sku','商品编号':'sku','商品名称':'name','商品名':'name','产品参数':'spec','参数':'spec','售价':'price','成本':'cost','到岸成本':'cost','佣金':'fee','税费':'tax','广告预算':'ad','退货损耗':'returns','目标acos':'acos'}
KEYS='sku name spec price cost fee tax ad returns acos'.split()
def parse(text):
    text=text.lstrip('\ufeff').strip()
    reader=csv.reader(io.StringIO(text,newline=''),delimiter='\t' if '\t' in text.partition('\n')[0] else ',',strict=True)
    head=[COLUMNS.get(k.strip().lower(),k.strip().lower()) for k in next(reader,[])]
    missing=set(KEYS[:5])-set(head)
    if missing:raise ValueError('缺少列：'+', '.join(sorted(missing)))
    if len(set(head))!=len(head):raise ValueError('列名重复')
    items=[];ids=set()
    for row in reader:
        if not any(x.strip() for x in row):continue
        if len(row)!=len(head):raise ValueError(f'第 {reader.line_num} 行列数不匹配，含逗号的字段请加双引号')
        obj={k:v.strip() for k,v in zip(head,row) if k in KEYS and (v.strip() or k in KEYS[:5])}
        sku=obj['sku'].casefold()
        if not sku or sku in ids:raise ValueError(f'第 {reader.line_num} 行 SKU 为空或重复')
        ids.add(sku);items.append(obj)
    if not items:raise ValueError('没有有效商品')
    return items
def pack(items):
    buf=io.BytesIO();table=io.StringIO(newline='')
    writer=csv.writer(table);writer.writerow(['SKU','商品名称','售价','成本','状态','提示','商品目录'])
    def safe(v):
        s=str(v)
        return "'"+s if s.lstrip().startswith(('=','+','-','@')) else s
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as out:
        for i,item in enumerate(items,1):
            row=item['row'];folder=f"{i:04}_"+re.sub(r'[^\w-]','_',row['sku'])[:64]
            writer.writerow(map(safe,[row['sku'],row['name'],row['price'],row['cost'],item['status'],item.get('error',''),folder]))
            out.writestr(folder+'/result.json',json.dumps({k:item[k] for k in ['row','status','error','steps'] if k in item},ensure_ascii=False,indent=2))
            for j,content in enumerate(item.get('files',[]),1):
                out.writestr(f'{folder}/materials-{j}.zip',base64.b64decode(content,validate=True))
        out.writestr('summary.csv',table.getvalue().encode('utf-8-sig'))
    return base64.b64encode(buf.getvalue()).decode()
