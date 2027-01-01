"""Excel format adapter for the local workflow."""
import base64,io,zipfile,csv
from openpyxl import load_workbook,Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import PatternFill,Font,Alignment
import batch_io
def read(d):
    raw=base64.b64decode(d['data'],validate=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist())>60_000_000:raise ValueError('工作簿解压后超过 60 MB')
        for n in z.namelist():
            if n.endswith('.xml') and b'<!DOCTYPE' in z.read(n).upper():raise ValueError('不支持含 DTD 的文件')
    wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    try:
        sheets=[s.title for s in wb.worksheets if s.sheet_state=='visible']
        if not d.get('sheet'):return sheets
        ws=wb[d['sheet']]
        if (ws.max_column or 0)>256 or (ws.max_row or 0)>50001:raise ValueError('支持最多 50000 行数据、256 列')
        buf=io.StringIO(newline='');writer=csv.writer(buf);header=False
        for idx,row in enumerate(ws.rows):
            if idx>=50001 or len(row)>256:raise ValueError('表格尺寸超限')
            if any(cell.data_type in ('f','e') for cell in row):raise ValueError(f'第 {idx+1} 行含公式或错误，请粘贴为值后导入')
            vals=[str(x.value) if x.value is not None else '' for x in row]
            if not any(vals):continue
            if not header:
                while vals and not vals[-1]:vals.pop()
                width=len(vals);header=True
            writer.writerow((vals+['']*width)[:width])
        return batch_io.parse(buf.getvalue())
    finally:wb.close()
def write(d):
    wb=Workbook();wb.remove(wb.active)
    def sheet(title,headers,widths,rows):
        ws=wb.create_sheet(title);ws.freeze_panes='B2';ws.sheet_view.showGridLines=False
        for i,w in enumerate(widths,1):ws.column_dimensions[get_column_letter(i)].width=w
        for i,values in enumerate([headers]+rows,1):
            ws.row_dimensions[i].height=31 if i==1 else 53
            for j,val in enumerate(values,1):
                x=ws.cell(i,j,val)
                if isinstance(val,str):x.data_type='s'
                x.fill=PatternFill('solid',fgColor='253654' if i==1 else 'EFF4FC' if i%2==0 else 'FFFFFF')
                x.font=Font(name='Microsoft YaHei',size=10,bold=i==1,color='FFFFFF' if i==1 else '23344E')
                x.alignment=Alignment(vertical='center',wrap_text=True)
                if i>1 and isinstance(val,(int,float)):x.number_format='#,##0.00'
        ws.auto_filter.ref=ws.dimensions
    def num(x):
        try:return float(x)
        except (ValueError,TypeError):return x
    inputs=[];results=[];checks=[]
    for it in d['items']:
        row=it['row'];sku=row['sku'];vals=it.get('result',{})
        inputs.append([row.get(k,'') if i<3 else num(row.get(k)) for i,k in enumerate(batch_io.KEYS)])
        results.append([sku,row['name'],it['status'],it.get('note',''),vals.get('copy',''),vals.get('voice',''),vals.get('prompts','')])
        checks.append([sku,it['status'],it.get('note',''),vals.get('qa','')])
    sheet('商品清单',batch_io.KEYS,[20,34,38,14,14,12,12,12,12,12],inputs)
    if not d.get('sample'):
        sheet('处理结果',['SKU','商品名','状态','提示','商品文案','配音稿','图片提示词'],[19,28,14,42,56,48,56],results)
        sheet('质检记录',['SKU','状态','提示','质检详情'],[19,15,45,95],checks)
    out=io.BytesIO();wb.save(out)
    return base64.b64encode(out.getvalue()).decode()
