FROM continuumio/miniconda3:latest

WORKDIR /home/excipients

RUN apt-get update && \
    apt-get clean;

RUN apt-get install vim -y
RUN apt-get install git -y
RUN apt-get install gcc -y



ADD environment.yml run.sh ./
RUN conda env create -f environment.yml
RUN echo "conda activate excipients-py3" >> ~/.bashrc
ENV PATH /opt/conda/envs/excipients-py3/bin:$PATH


ARG GIT_TOKEN=$GIT_TOKEN

ADD excipients excipients
RUN chmod +x run.sh

EXPOSE 8093
ENTRYPOINT "./run.sh"