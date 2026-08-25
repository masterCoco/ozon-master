"""Excel导出路由"""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from io import BytesIO
from app.database import get_db
from app.models import Product

router = APIRouter(prefix="/api/export", tags=["数据导出"])


@router.get("/products")
def export_products(db: Session = Depends(get_db), status: str = Query(None)):
    """导出商品列表为Excel"""
    query = db.query(Product)
    if status and status != "all":
        query = query.filter(Product.status == status)
    products = query.order_by(Product.created_at.desc()).all()
    
    # 动态导入openpyxl
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except ImportError:
        # 如果没有openpyxl，生成CSV
        return _export_csv(products)
    
    wb = Workbook()
    ws = wb.active
    ws.title = "商品列表"
    
    # 样式定义
    header_font = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="6366F1", end_color="6366F1", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell_alignment = Alignment(vertical="center", wrap_text=True)
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )
    
    # 表头
    headers = [
        "ID", "中文标题", "俄语标题", "进货价(¥)", "Ozon售价(₽)",
        "利润率(%)", "状态", "类目", "重量(kg)", "包装尺寸",
        "关键词", "创建时间", "更新时间", "1688链接"
    ]
    
    status_map = {
        "draft": "待 AI", "optimized": "待补字段",
        "listed": "已上架", "archived": "已归档"
    }
    
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    # 数据行
    for row, p in enumerate(products, 2):
        data = [
            p.id,
            p.title_cn or "",
            p.title_ru or "",
            p.price_cny or 0,
            p.price_rub or 0,
            p.profit_margin or 0,
            status_map.get(p.status, p.status),
            p.category or "",
            p.weight_kg or 0,
            p.package_size or "",
            p.keywords or "",
            p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
            p.updated_at.strftime("%Y-%m-%d %H:%M") if p.updated_at else "",
            p.source_url or "",
        ]
        for col, value in enumerate(data, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.alignment = cell_alignment
            cell.border = thin_border
    
    # 列宽
    widths = [6, 30, 30, 12, 14, 12, 10, 14, 10, 15, 20, 16, 16, 35]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = w
    
    # 冻结首行
    ws.freeze_panes = "A2"
    
    # 输出
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=ozon_products.xlsx"}
    )


def _export_csv(products):
    """CSV格式兜底导出"""
    import csv
    output = BytesIO()
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(["ID", "中文标题", "进货价CNY", "售价RUB", "利润率%", "状态", "类目"])
    for p in products:
        writer.writerow([
            p.id, p.title_cn or "", p.price_cny or 0, p.price_rub or 0,
            p.profit_margin or 0, p.status, p.category or ""
        ])
    output.seek(0)
    
    return StreamingResponse(
        output,
        media_type="text/csv; charset=utf-8-sig",
        headers={"Content-Disposition": "attachment; filename=ozon_products.csv"}
    )
