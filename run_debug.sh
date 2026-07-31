#!/bin/bash
cd /home/user/公共的/dutianbo/PatentPreOne
echo "=== IP预审智能系统 调试模式 ==="
echo "Python: $(/home/user/miniconda3/envs/swift/bin/python --version 2>&1)"
echo "Conda: /home/user/miniconda3/envs/swift/bin/python"
echo "QT_IM_MODULE=${QT_IM_MODULE}"
echo "--- 启动中，错误信息将显示在此 ---"
echo ""
/home/user/miniconda3/envs/swift/bin/python -u qt/main.py
exit_code=$?
if [ $exit_code -ne 0 ]; then
    echo ""
    read -p "=== 程序异常退出（代码 $exit_code），按回车键关闭窗口 ==="
fi
