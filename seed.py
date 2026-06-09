"""
数据导入脚本：将 Excel 模拟数据导入数据库
运行前先启动一次 app.py 以创建数据库表结构
"""
import os
import sys
from datetime import datetime, date

import openpyxl
from app import app
from models import db, User, DeviceCategory, Device, DeviceMaintenance
from models import WaterQualityRecord, WaterQualityStandard
from models import ProductionRecord, EnergyConsumption, ShiftSchedule
from models import AlarmRule, AlarmRecord, OperationLog, SystemConfig
from models import AreaWaterUsage


def get_cell_value(cell):
    """安全获取单元格值"""
    if cell is None:
        return None
    return cell.value


def parse_date(val):
    """解析日期"""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        try:
            return datetime.strptime(val.strip(), "%Y-%m-%d").date()
            if val.strip():
                return datetime.strptime(val.strip(), "%Y-%m-%d").date()
        except ValueError:
            pass
    return None


def parse_datetime(val):
    """解析日期时间"""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    if isinstance(val, str):
        val = val.strip()
        for fmt in ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"]:
            try:
                return datetime.strptime(val, fmt)
            except ValueError:
                continue
    return None


def import_users(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        # id, username, password, real_name, phone, role, is_active
        user = User(
            username=str(row[1]),
            real_name=str(row[3]) if row[3] else "",
            phone=str(row[4]) if row[4] else "",
            role=str(row[5]) if row[5] else "user",
            is_active=bool(row[6]) if row[6] is not None else True,
        )
        user.set_password(str(row[2]) if row[2] else "123456")
        db.session.add(user)
        count += 1
    db.session.commit()
    print(f"  用户: {count} 条")
    return count


def import_device_categories(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        cat = DeviceCategory(
            name=str(row[1]),
            code=str(row[2]) if row[2] else "",
            description=str(row[3]) if row[3] else "",
        )
        db.session.add(cat)
        count += 1
    db.session.commit()
    print(f"  设备分类: {count} 条")
    return count


def import_devices(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        dev = Device(
            device_code=str(row[0]),
            device_name=str(row[1]),
            category_id=int(row[2]) if row[2] else None,
            model=str(row[3]) if row[3] else "",
            location=str(row[4]) if row[4] else "",
            status=str(row[5]) if row[5] else "running",
            install_date=parse_date(row[6]),
            manufacturer=str(row[7]) if row[7] else "",
            remark=str(row[8]) if row[8] else "",
        )
        db.session.add(dev)
        count += 1
    db.session.commit()
    print(f"  设备: {count} 条")
    return count


def import_water_standards(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        std = WaterQualityStandard(
            indicator=str(row[0]),
            indicator_name=str(row[1]) if row[1] else "",
            unit=str(row[2]) if row[2] else "",
            min_value=float(row[3]) if row[3] is not None else None,
            max_value=float(row[4]) if row[4] is not None else None,
            standard=str(row[5]) if row[5] else "",
        )
        db.session.add(std)
        count += 1
    db.session.commit()
    print(f"  水质标准: {count} 条")
    return count


def import_water_quality(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        rec = WaterQualityRecord(
            point_name=str(row[1]),
            ph_value=float(row[2]) if row[2] is not None else None,
            turbidity=float(row[3]) if row[3] is not None else None,
            residual_chlorine=float(row[4]) if row[4] is not None else None,
            cod=float(row[5]) if row[5] is not None else None,
            ammonia_nitrogen=float(row[6]) if row[6] is not None else None,
            total_bacteria=int(row[7]) if row[7] is not None else None,
            monitor_time=parse_datetime(row[8]) or datetime.now(),
            create_by=str(row[9]) if row[9] else "",
        )
        db.session.add(rec)
        count += 1
        if count % 50 == 0:
            db.session.flush()
    db.session.commit()
    print(f"  水质记录: {count} 条")
    return count


def import_device_maintenance(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        rec = DeviceMaintenance(
            device_code=str(row[1]),
            device_name=str(row[2]) if row[2] else "",
            maintenance_type=str(row[3]) if row[3] else "",
            description=str(row[4]) if row[4] else "",
            maintenance_person=str(row[5]) if row[5] else "",
            maintenance_date=parse_date(row[6]),
            cost=float(row[7]) if row[7] else 0,
            remark=str(row[8]) if row[8] else "",
        )
        db.session.add(rec)
        count += 1
    db.session.commit()
    print(f"  设备维护记录: {count} 条")
    return count


def import_production(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        rec = ProductionRecord(
            record_date=parse_date(row[1]) or date.today(),
            shift=str(row[2]) if row[2] else "",
            team=str(row[3]) if row[3] else "",
            inlet_flow=float(row[4]) if row[4] is not None else None,
            outlet_flow=float(row[5]) if row[5] is not None else None,
            pac_dosage=float(row[6]) if row[6] is not None else None,
            pam_dosage=float(row[7]) if row[7] is not None else None,
            chlorine_dosage=float(row[8]) if row[8] is not None else None,
            power_consumption=float(row[9]) if row[9] is not None else None,
            operator=str(row[10]) if row[10] else "",
            remark=str(row[11]) if row[11] else "",
        )
        db.session.add(rec)
        count += 1
    db.session.commit()
    print(f"  生产运行记录: {count} 条")
    return count


def import_energy(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        rec = EnergyConsumption(
            record_date=parse_date(row[1]) or date.today(),
            total_power=float(row[2]) if row[2] is not None else None,
            unit_power=float(row[3]) if row[3] is not None else None,
            chemical_cost=float(row[4]) if row[4] is not None else None,
            total_cost=float(row[5]) if row[5] is not None else None,
            daily_output=float(row[6]) if row[6] is not None else None,
            remark=str(row[7]) if row[7] else "",
        )
        db.session.add(rec)
        count += 1
    db.session.commit()
    print(f"  能耗数据: {count} 条")
    return count


def import_shift(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        rec = ShiftSchedule(
            schedule_date=parse_date(row[1]) or date.today(),
            shift=str(row[2]) if row[2] else "",
            team_name=str(row[3]) if row[3] else "",
            leader=str(row[4]) if row[4] else "",
            members=str(row[5]) if row[5] else "",
            remark=str(row[6]) if row[6] else "",
        )
        db.session.add(rec)
        count += 1
    db.session.commit()
    print(f"  排班表: {count} 条")
    return count


def import_alarm_rules(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        rule = AlarmRule(
            rule_name=str(row[0]),
            alarm_type=str(row[1]) if row[1] else "",
            alarm_level=str(row[2]) if row[2] else "一般",
            condition_desc=str(row[3]) if row[3] else "",
            is_active=bool(row[4]) if row[4] is not None else True,
        )
        db.session.add(rule)
        count += 1
    db.session.commit()
    print(f"  报警规则: {count} 条")
    return count


def import_alarm_records(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        rec = AlarmRecord(
            alarm_type=str(row[1]) if row[1] else "",
            alarm_level=str(row[2]) if row[2] else "一般",
            source=str(row[3]) if row[3] else "",
            description=str(row[4]) if row[4] else "",
            status=str(row[5]) if row[5] else "pending",
            confirmed_by=str(row[6]) if row[6] else "",
            confirmed_at=parse_datetime(row[7]),
            handling_note=str(row[8]) if row[8] else "",
            resolved_at=parse_datetime(row[9]),
            created_at=parse_datetime(row[10]) or datetime.now(),
        )
        db.session.add(rec)
        count += 1
    db.session.commit()
    print(f"  报警记录: {count} 条")
    return count


def import_operation_logs(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        log = OperationLog(
            username=str(row[1]),
            real_name=str(row[2]) if row[2] else "",
            action=str(row[3]) if row[3] else "",
            detail=str(row[4]) if row[4] else "",
            ip_address=str(row[5]) if row[5] else "127.0.0.1",
            created_at=parse_datetime(row[6]) or datetime.now(),
        )
        db.session.add(log)
        count += 1
    db.session.commit()
    print(f"  操作日志: {count} 条")
    return count


def import_system_config(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        conf = SystemConfig(
            config_key=str(row[0]),
            config_value=str(row[1]) if row[1] else "",
            description=str(row[2]) if row[2] else "",
        )
        db.session.add(conf)
        count += 1
    db.session.commit()
    print(f"  系统配置: {count} 条")
    return count


def import_area_water_usage(ws):
    count = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[1]:
            continue
        from datetime import datetime as dt_mod
        rec = AreaWaterUsage(
            area_name=str(row[1]),
            usage_amount=float(row[2]) if row[2] is not None else None,
            flow_rate=float(row[3]) if row[3] is not None else None,
            pressure=float(row[4]) if row[4] is not None else None,
            record_time=parse_datetime(row[5]) or datetime.now(),
        )
        db.session.add(rec)
        count += 1
        if count % 200 == 0:
            db.session.flush()
    db.session.commit()
    print(f"  区域用水数据: {count} 条")
    return count


def main():
    excel_path = "水厂智慧平台_模拟数据.xlsx"
    if not os.path.exists(excel_path):
        print(f"[错误] 找不到文件: {excel_path}")
        print("请先运行 generate_mock_data.py 生成模拟数据")
        sys.exit(1)

    print("=" * 50)
    print("水厂智慧管理平台 - 数据导入工具")
    print("=" * 50)

    wb = openpyxl.load_workbook(excel_path, data_only=True)
    print(f"\n读取 Excel 文件: {excel_path}")
    print(f"工作表列表: {wb.sheetnames}")

    with app.app_context():
        # 清空旧数据
        print("\n[1/2] 清空旧数据...")
        for model in [OperationLog, AlarmRecord, AlarmRule, ShiftSchedule,
                      EnergyConsumption, ProductionRecord, DeviceMaintenance,
                      Device, DeviceCategory, WaterQualityRecord,
                      WaterQualityStandard, SystemConfig, User,
                      AreaWaterUsage]:
            model.query.delete()
        db.session.commit()
        print("  完成")

        # 导入数据
        print("[2/2] 开始导入...")
        sheet_map = {
            "用户表": import_users,
            "设备分类": import_device_categories,
            "设备台账": import_devices,
            "水质标准": import_water_standards,
            "水质监测记录": import_water_quality,
            "设备维护记录": import_device_maintenance,
            "生产运行记录": import_production,
            "能耗数据": import_energy,
            "排班表": import_shift,
            "报警规则": import_alarm_rules,
            "报警记录": import_alarm_records,
            "操作日志": import_operation_logs,
            "系统配置": import_system_config,
            "区域用水数据": import_area_water_usage,
        }

        total = 0
        for sheet_name, import_func in sheet_map.items():
            if sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                c = import_func(ws)
                total += c
            else:
                print(f"  跳过: {sheet_name} (未找到)")

        print(f"\n导入完成！共导入 {total} 条数据")

    wb.close()


if __name__ == "__main__":
    main()
