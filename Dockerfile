FROM continuumio/miniconda3:4.11.0

WORKDIR /home/excipients

RUN apt-get update && \
    apt-get clean;

RUN apt-get install vim -y
RUN apt-get install git -y
RUN apt-get install gcc -y
RUN apt-get install libcairo2 libcairo2-dev -y



ADD requirements.txt run.sh ./
RUN conda create -c rdkit rdkit python=2.7.18 --name excipients-py2 -y
RUN echo "conda activate excipients-py2" >> ~/.bashrc
RUN echo "export LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH" >> ~/.bashrc
ENV PATH /opt/conda/envs/excipients-py2/bin:$PATH
ENV LD_LIBRARY_PATH /usr/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH 

RUN pip install -r requirements.txt
RUN apt-get install python-setuptools -y
RUN pip install gevent==22.10.2


ARG GIT_TOKEN=$GIT_TOKEN

ADD excipients excipients
RUN chmod +x run.sh

EXPOSE 8093
ENTRYPOINT "./run.sh"