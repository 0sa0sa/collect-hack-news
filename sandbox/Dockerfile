FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
RUN pip install --no-cache-dir playwright==1.58.0
USER pwuser
WORKDIR /work
COPY --chown=pwuser record.py /opt/sandbox/record.py
ENTRYPOINT ["bash", "-c", "cd /work/exp && if [ -f setup.sh ]; then bash setup.sh; fi && python /opt/sandbox/record.py"]
