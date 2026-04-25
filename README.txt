接料AI辨識（Windows 10/11）— 免事先安裝 Python 的一鍵打包包

你要做的事（Windows 10/11）：
1) 解壓縮本資料夾
2) 直接雙擊：BUILD_EXE_NO_PYTHON.bat
3) 打包完成後 EXE 位置：
   dist\接料AI辨識\接料AI辨識.exe

Log 存檔：
- 優先存到 D:\AI test
- 若無法寫入，會改存到本專案的 .\log\ 並在畫面提示

注意：
- 第一次打包需要網路（下載官方 Python embeddable runtime + 套件）。
- 打包完成後 EXE 可離線執行，不需要安裝 Python。
