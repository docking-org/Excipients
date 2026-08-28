
FROM continuumio/anaconda3:latest

RUN apt-get update && \
    apt-get install -y git gcc g++ && \
    apt-get clean;


WORKDIR /home/excipients
COPY environment.yml ./

RUN conda env create -f environment.yml 
RUN echo "conda activate excipients-py3" > ~/.bashrc
ENV PATH /opt/conda/envs/excipients-py3/bin:$PATH

COPY run.sh ./

COPY excipients excipients

RUN chmod +x run.sh
EXPOSE 8093

ENTRYPOINT ["./run.sh"]

