import ast
import importlib.util
import os
import sys
from pathlib import Path


def check_syntax_all(root_dir: Path) -> list[str]:
    issues: list[str] = []
    for py_file in sorted(root_dir.rglob("*.py")):
        if py_file.name == "doctor.py":
            continue
        try:
            source = py_file.read_text(encoding="utf-8")
            ast.parse(source, filename=str(py_file))
        except SyntaxError as exc:
            issues.append(
                f"[خطأ صياغة] الملف: {py_file.relative_to(root_dir)} | السطر: {exc.lineno} | السبب: {exc.msg}"
            )
        except Exception as exc:
            issues.append(
                f"[خطأ قراءة] الملف: {py_file.relative_to(root_dir)} | السبب: {exc}"
            )
    return issues


def check_project_structure(root_dir: Path) -> list[str]:
    issues: list[str] = []
    required_files = [
        root_dir / "app.py",
        root_dir / "provider.py",
        root_dir / "static" / "theme.css",
        root_dir / "templates" / "index.html",
    ]
    for path in required_files:
        if not path.exists():
            issues.append(f"[ملف مفقود] {path.relative_to(root_dir)} غير موجود في المسار الصحيح.")
    return issues


def check_dependencies() -> list[str]:
    issues: list[str] = []
    required = ["flask", "PIL"]
    for mod in required:
        if importlib.util.find_spec(mod) is None:
            pkg_name = "Pillow" if mod == "PIL" else mod
            issues.append(f"[مكتبة ناقصة] المكتبة '{pkg_name}' غير مثبتة في بيئة بايثون الحالية.")
    return issues


def run_doctor() -> int:
    root = Path(__file__).resolve().parent
    print("=" * 56)
    print("LOD AI Doctor — فحص سلامة الملفات والأكواد")
    print(f"المسار: {root}")
    print(f"إصدار بايثون: {sys.version.split()[0]}")
    print("=" * 56)

    all_issues: list[str] = []
    all_issues.extend(check_project_structure(root))
    all_issues.extend(check_dependencies())
    all_issues.extend(check_syntax_all(root))

    if not all_issues:
        print("النتيجة: ممتاز! جميع الملفات والمكتبات والصياغات سليمة 100%.")
        return 0

    print(f"تم رصد ({len(all_issues)}) ملاحظة/خطأ:")
    for idx, item in enumerate(all_issues, start=1):
        print(f"  {idx}. {item}")
    return 1


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUTF8", "1")
    sys.exit(run_doctor())
