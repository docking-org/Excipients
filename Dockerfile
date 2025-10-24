
FROM continuumio/anaconda3:latest

RUN apt-get update && \
    apt-get clean;

RUN apt-get install git -y
RUN apt-get install gcc g++ -y

WORKDIR /home/excipients
ADD run.sh environment.yml ./

RUN conda env create -f environment.yml 
RUN echo "conda activate excipients-py3" > ~/.bashrc
ENV PATH /opt/conda/envs/excipients-py3/bin:$PATH

ARG GIT_TOKEN=$GIT_TOKEN

ADD excipients excipients

RUN chmod +x run.sh
EXPOSE 8093

ENTRYPOINT "./run.sh"

