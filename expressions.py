"""Small non-executable field interpolation language."""
import json,re,math
def evaluate(expr,base,outputs):
    def sub(m):
        path,*ops=[p.strip() for p in m[1].split('|')]
        src,*parts=path.split('.')
        if not parts:raise ValueError('使用 input.name 或 节点ID.字段')
        v=base if src=='input' else outputs.get(src)
        for part in parts:
            if isinstance(v,str):v=json.loads(v)
            if isinstance(v,dict) and part in v:v=v[part]
            elif isinstance(v,list) and part.isdigit() and int(part)<len(v):v=v[int(part)]
            else:raise ValueError('找不到字段 '+path)
        if v is None:raise ValueError('字段为空 '+path)
        v=v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,separators=(',',':'))
        for op in ops:
            if op=='trim':v=v.strip()
            elif op=='upper':v=v.upper()
            elif op=='lower':v=v.lower()
            elif re.fullmatch(r'(mul|add):-?\d+(\.\d+)?',op):
                x=float(v);y=float(op.split(':')[1]);z=x*y if op.startswith('mul') else x+y
                if not math.isfinite(z):raise ValueError('需要有效数字')
                v=str(int(z)) if z.is_integer() else str(z)
            else:raise ValueError('未知变换 '+op)
        return v
    if not re.search(r'{{[^{}]+}}',expr) or re.search(r'{{|}}',re.sub(r'{{[^{}]+}}','',expr)):raise ValueError('请检查表达式括号')
    return re.sub(r'{{([^{}]+)}}',sub,expr)
