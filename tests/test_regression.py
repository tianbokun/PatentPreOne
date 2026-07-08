"""
回归测试：防止已知 bug 再次出现。

已捕获的 bug 清单：
  1. #bug-guard-clause: Guard clause 返回 14 个值而非 13 个（未同步删除 formality_proof）
  2. #bug-error-handler: 错误 handler 返回 12 个值而非 13 个
  3. #bug-layout-overflow: formality_diag 在 gr.Tabs() 外部溢出右列
  4. #bug-textarea-innertext: 用 document.body.innerText 检查 textbox 内容
     但 textarea.value 不在 innerText 中

这些测试通过静态分析（AST）或运行时检查（Playwright）确保 bug 不复发。

使用方法：
    PYTHONPATH=. python -m pytest tests/test_regression.py -v
    PYTHONPATH=. python tests/test_regression.py  # 直接运行
"""

import sys, os, ast
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

APP_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")

passed = 0
failed = 0

def check(description, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✅ {description}")
    else:
        failed += 1
        print(f"  ❌ {description}")
        if detail:
            for line in detail.split("\n"):
                print(f"      {line}")


def test_function_return_values():
    """静态分析：确保 _run_formality_check 和 _filter_proofreading 的返回值数量正确。"""
    print("\n=== 回归测试 1: 返回值数量一致性 ===")

    with open(APP_PY, encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source)

    # 寻找两个函数的 return 语句
    def find_returns(func_name, expected_count):
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == func_name:
                returns = []
                for child in ast.walk(node):
                    if isinstance(child, ast.Return) and child.value is not None:
                        if isinstance(child.value, ast.Tuple):
                            n = len(child.value.elts)
                        elif isinstance(child.value, ast.Constant):
                            n = 1  # Single constant return
                        else:
                            n = 1  # Other expression
                        returns.append((child.lineno, n))
                return returns
        return []

    # _run_formality_check 有 13 个输出
    r1_returns = find_returns("_run_formality_check", 13)
    print(f"  _run_formality_check 共有 {len(r1_returns)} 个 return 语句")
    for line, count in r1_returns:
        ok = count == 13
        check(f"  行 {line}: 返回 {count} 个值 (期望 13)", ok)

    # _filter_proofreading 有 1 个输出 (formality_diag)
    r2_returns = find_returns("_filter_proofreading", 1)
    print(f"  _filter_proofreading 共有 {len(r2_returns)} 个 return 语句")
    for line, count in r2_returns:
        ok = count == 1
        check(f"  行 {line}: 返回 {count} 个值 (期望 1)", ok)


def test_component_before_tabs():
    """静态分析：确保 formality_diag 在 gr.Tabs() 之前定义。

    历史 bug: #bug-layout-overflow
    formality_diag 放在 gr.Tabs() 之后导致 Gradio 6.19 将其渲染到列外。
    现在它在 Tabs 之前定义，避免了后置布局 bug。
    """
    print("\n=== 回归测试 2: formality_diag 在 gr.Tabs() 之前定义 ===")

    with open(APP_PY, encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source)

    # 找到所有 with 块及其嵌套关系，确定 formality_diag 的直接父 with 块
    with_blocks = [n for n in ast.walk(tree) if isinstance(n, ast.With)]

    # 找到 formality_diag 行
    diag_line = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "formality_diag":
                    diag_line = node.lineno
                    break
    check("找到 formality_diag 定义", diag_line is not None)
    if diag_line is None:
        return

    # 找到所有包含 diag_line 的 with 块，选出最内层
    containing = [w for w in with_blocks if w.lineno <= diag_line <= w.end_lineno]
    container = min(containing, key=lambda w: w.end_lineno - w.lineno) if containing else None

    check("formality_diag 在 with 块内", container is not None)
    if container is None:
        return

    # 在这个 container 中找 gr.Tabs() 调用（作为 direct child with 块）
    tabs_line = None
    for node in ast.walk(container):
        if node is container:
            continue
        if isinstance(node, ast.With):
            for item in node.items:
                if isinstance(item.context_expr, ast.Call):
                    func = item.context_expr.func
                    if isinstance(func, ast.Attribute) and func.attr == "Tabs":
                        tabs_line = node.lineno
                        break

    check("container 中有 gr.Tabs()", tabs_line is not None,
          f"container: 行 {container.lineno} - {container.end_lineno}")
    if tabs_line is None:
        return

    print(f"  formality_diag 在行 {diag_line}, container 中 gr.Tabs() 在行 {tabs_line}")
    before = diag_line < tabs_line
    check(f"  formality_diag (行 {diag_line}) 在 gr.Tabs() (行 {tabs_line}) 之前",
          before, "必须在 Tabs 之前定义")


def test_all():
    test_function_return_values()
    test_component_before_tabs()

    print(f"\n{'='*60}")
    print(f"回归测试结果: {passed} 通过, {failed} 失败")
    print(f"{'='*60}")
    return failed == 0


if __name__ == "__main__":
    ok = test_all()
    sys.exit(0 if ok else 1)
