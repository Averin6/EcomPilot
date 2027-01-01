"""Transparent local readiness rubric. No model, sales forecasts or platform approval."""
import math
import re


def ready(product, output=None):
    result = output or {}
    qa = str(result.get('qa') or '')
    copy = str(result.get('copy') or '').strip()
    title, _, body = copy.partition('\n')
    picture = bool(result.get('picture')) if output is not None else bool(product.get('photo'))
    sections = []
    tips = []

    def section(label):
        sections.append(dict(label=label, earned=0, limit=0, checks=[]))

    def check(points, label, ok, action, priority=1):
        part = sections[-1]
        part['limit'] += points
        part['checks'].append(dict(label=label, points=points, passed=bool(ok)))
        if ok:
            part['earned'] += points
        else:
            tips.append(dict(action=action, points=points, priority=priority))

    def number(key):
        try:
            value = float(product.get(key))
            if math.isfinite(value):
                return value
        except (ValueError, TypeError, OverflowError):
            pass
        return -1

    section('商品资料')
    for key, name, pts in [('sku','SKU',5), ('name','品名',5), ('spec','商品规格',10)]:
        check(pts, name+'已填写', str(product.get(key) or '').strip(), '补全'+name+'后重新生成素材。', 0)
    section('定价')
    price, cost = number('price'), number('cost')
    check(10, '有效售价与成本', price > 0 and cost >= 0, '填写正数售价和非负成本。', 0)
    check(5, '售价高于成本', price > cost >= 0, '复核进货成本与售价，再测算含佣金利润。')
    section('商品文案')
    check(10, '标题 1–120 字符', 0 < len(title) <= 120,
          '把标题缩短到 120 字符以内。' if title else '添加含品类和核心规格的标题。', 0)
    check(5, '详情正文已填写', body.strip(), '标题换行后补充用途和真实卖点。')
    check(5, '标题未触发长度提醒', 0 < len(title) <= 120 and
          bool(re.search(r'✅\s+length\b', qa)), ('标题共 '+str(len(title))+' 字符。可补充已核实的规格或用途，避免堆砌关键词。'
          if 'length' in qa else '运行标题检查，复核关键词与长度。'), 2)
    section('主图')
    check(10, '提供主图', picture, '将商品图连接到质检节点和素材包。', 0)
    image_report = qa.rsplit('平台:', 1)[-1] if '平台:' in qa else ''
    if not picture:
        image_tip='上传或生成主图，再运行主图质检。'
    elif not image_report:
        image_tip='把首图作为上架质检的输入，重新检查背景、尺寸和文件大小。'
    elif re.search(r'❌\s+white_bg', image_report):
        image_tip='换用白底商品图作主图，场景图移至详情页。'
    else:
        image_tip='依据主图报告修正尺寸、背景或文件大小并复检。'
    check(15, '通过主图硬性检查', picture and '✅' in image_report and '❌' not in image_report
          and '总判定: ✅' in image_report,
          image_tip, 0 if picture else 1)
    check(5, '构图与背景无警告', picture and 'coverage' in image_report and
          not re.search(r'[⚠❌]️?\s+(coverage|bg_uniformity)', image_report),
          '检查主体留白与背景，按本地规则将主体占比调整至 70%–92%。', 2)
    section('一致性与交付')
    check(5, '数字可溯源', '全部可溯源' in qa, '核对文案及配音中的数值与商品规格，再运行质检。')
    check(5, '配音时长达标', '✅ 时长达标' in qa, '按 15 秒目标调整口播并试听。')
    check(5, '已打包', result.get('packed'), '连接导出节点，生成上架素材包。')
    return dict(total=sum(x['earned'] for x in sections), sections=sections,
                tips=sorted(tips, key=lambda t:(t['priority'], -t['points'])),
                evaluated=bool(qa))
