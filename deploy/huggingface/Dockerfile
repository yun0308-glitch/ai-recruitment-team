# Hugging Face Spaces（Docker）用：照原本的 main.py web 啟動，保留 MCP 與 A2A
FROM python:3.12-slim

# Spaces 以 uid 1000 執行
RUN useradd -m -u 1000 user
# 示範案件裡存的是本機的絕對路徑（履歷檔案），建一個同名路徑指向程式資料夾；由 build_hf_space.py 填入
RUN mkdir -p "$(dirname "__LOCAL_ROOT__")" && ln -s /home/user/app "__LOCAL_ROOT__"
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    VAR_DIR=/home/user/app/var \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_ENABLE_CORS=false \
    STREAMLIT_SERVER_ENABLE_XSRF_PROTECTION=false \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

COPY --chown=user . .
EXPOSE 7860
CMD ["sh", "start.sh"]
