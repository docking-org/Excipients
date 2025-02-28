FROM continuumio/miniconda3:4.11.0

RUN apt-get update && \
    apt-get clean;

RUN apt-get install vim -y
RUN apt-get install git -y
RUN apt-get install gcc -y

WORKDIR /home/excipients
ADD environment.yml run.sh ./
RUN conda env create -f environment.yml -y
RUN echo "conda activate excipients" >> ~/.bashrc
ENV PATH /opt/conda/envs/excipients/bin:$PATH

ADD excipients excipients
RUN chmod +x run.sh

EXPOSE 8089
ENTRYPOINT "./run.sh"
