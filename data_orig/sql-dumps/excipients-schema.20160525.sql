--
-- PostgreSQL database dump
--

-- Dumped from database version 9.4.6
-- Dumped by pg_dump version 9.5.3

SET statement_timeout = 0;
SET lock_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SET check_function_bodies = false;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: plpgsql; Type: EXTENSION; Schema: -; Owner: 
--

CREATE EXTENSION IF NOT EXISTS plpgsql WITH SCHEMA pg_catalog;


--
-- Name: EXTENSION plpgsql; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION plpgsql IS 'PL/pgSQL procedural language';


--
-- Name: intarray; Type: EXTENSION; Schema: -; Owner: 
--

CREATE EXTENSION IF NOT EXISTS intarray WITH SCHEMA public;


--
-- Name: EXTENSION intarray; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION intarray IS 'functions, operators, and index support for 1-D arrays of integers';


--
-- Name: rdkit; Type: EXTENSION; Schema: -; Owner: 
--

CREATE EXTENSION IF NOT EXISTS rdkit WITH SCHEMA public;


--
-- Name: EXTENSION rdkit; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION rdkit IS 'Cheminformatics functionality for PostgreSQL.';


SET search_path = public, pg_catalog;

--
-- Name: dosage_units; Type: TYPE; Schema: public; Owner: excipients
--

CREATE TYPE dosage_units AS ENUM (
    '%',
    'GM',
    'MG',
    'ML',
    'NA',
    '%V/V',
    '%W/V',
    '%W/W',
    'PotencyUnit'
);


ALTER TYPE dosage_units OWNER TO excipients;

--
-- Name: synonym_kinds; Type: TYPE; Schema: public; Owner: excipients
--

CREATE TYPE synonym_kinds AS ENUM (
    'UNKNOWN',
    'CAS',
    'UNII',
    'WHO',
    'TRADE',
    'COMPOUND'
);


ALTER TYPE synonym_kinds OWNER TO excipients;

SET default_tablespace = '';

SET default_with_oids = false;

--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: excipients
--

CREATE TABLE alembic_version (
    version_num character varying(32) NOT NULL
);


ALTER TABLE alembic_version OWNER TO excipients;

--
-- Name: dosage; Type: TABLE; Schema: public; Owner: excipients
--

CREATE TABLE dosage (
    dosage_id integer NOT NULL,
    excipient_fk integer NOT NULL,
    route character varying(75) NOT NULL,
    form character varying NOT NULL,
    potency_amount numeric(12,7),
    potency_units dosage_units
);


ALTER TABLE dosage OWNER TO excipients;

--
-- Name: dosage_dosage_id_seq; Type: SEQUENCE; Schema: public; Owner: excipients
--

CREATE SEQUENCE dosage_dosage_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER TABLE dosage_dosage_id_seq OWNER TO excipients;

--
-- Name: dosage_dosage_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: excipients
--

ALTER SEQUENCE dosage_dosage_id_seq OWNED BY dosage.dosage_id;


--
-- Name: excipient; Type: TABLE; Schema: public; Owner: excipients
--

CREATE TABLE excipient (
    excipient_id integer NOT NULL,
    kind character varying(13),
    token character varying(100) NOT NULL,
    name character varying NOT NULL,
    added timestamp without time zone DEFAULT now() NOT NULL,
    raw_data jsonb DEFAULT '[]'::jsonb,
    deprecated boolean DEFAULT false NOT NULL
);


ALTER TABLE excipient OWNER TO excipients;

--
-- Name: excipient_excipient_id_seq; Type: SEQUENCE; Schema: public; Owner: excipients
--

CREATE SEQUENCE excipient_excipient_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER TABLE excipient_excipient_id_seq OWNER TO excipients;

--
-- Name: excipient_excipient_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: excipients
--

ALTER SEQUENCE excipient_excipient_id_seq OWNED BY excipient.excipient_id;


--
-- Name: mol_excipient; Type: TABLE; Schema: public; Owner: excipients
--

CREATE TABLE mol_excipient (
    excipient_id integer NOT NULL,
    smiles mol NOT NULL,
    zinc_sub_ids integer[],
    zinc_cache jsonb
);


ALTER TABLE mol_excipient OWNER TO excipients;

--
-- Name: non_excipient; Type: TABLE; Schema: public; Owner: excipients
--

CREATE TABLE non_excipient (
    excipient_id integer NOT NULL,
    reason character varying NOT NULL
);


ALTER TABLE non_excipient OWNER TO excipients;

--
-- Name: synonym; Type: TABLE; Schema: public; Owner: excipients
--

CREATE TABLE synonym (
    synonym_id integer NOT NULL,
    excipient_fk integer NOT NULL,
    kind synonym_kinds NOT NULL,
    value character varying NOT NULL
);


ALTER TABLE synonym OWNER TO excipients;

--
-- Name: synonym_synonym_id_seq; Type: SEQUENCE; Schema: public; Owner: excipients
--

CREATE SEQUENCE synonym_synonym_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER TABLE synonym_synonym_id_seq OWNER TO excipients;

--
-- Name: synonym_synonym_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: excipients
--

ALTER SEQUENCE synonym_synonym_id_seq OWNED BY synonym.synonym_id;


--
-- Name: dosage_id; Type: DEFAULT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY dosage ALTER COLUMN dosage_id SET DEFAULT nextval('dosage_dosage_id_seq'::regclass);


--
-- Name: excipient_id; Type: DEFAULT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY excipient ALTER COLUMN excipient_id SET DEFAULT nextval('excipient_excipient_id_seq'::regclass);


--
-- Name: synonym_id; Type: DEFAULT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY synonym ALTER COLUMN synonym_id SET DEFAULT nextval('synonym_synonym_id_seq'::regclass);


--
-- Name: dosage_pkey; Type: CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY dosage
    ADD CONSTRAINT dosage_pkey PRIMARY KEY (dosage_id);


--
-- Name: excipient_pkey; Type: CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY excipient
    ADD CONSTRAINT excipient_pkey PRIMARY KEY (excipient_id);


--
-- Name: mol_excipient_pkey; Type: CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY mol_excipient
    ADD CONSTRAINT mol_excipient_pkey PRIMARY KEY (excipient_id);


--
-- Name: non_excipient_pkey; Type: CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY non_excipient
    ADD CONSTRAINT non_excipient_pkey PRIMARY KEY (excipient_id);


--
-- Name: synonym_pkey; Type: CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY synonym
    ADD CONSTRAINT synonym_pkey PRIMARY KEY (synonym_id);


--
-- Name: ix_dosage_excipient_fk; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_dosage_excipient_fk ON dosage USING btree (excipient_fk);


--
-- Name: ix_dosage_form_ts; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_dosage_form_ts ON dosage USING gist (to_tsvector('english'::regconfig, (form)::text));


--
-- Name: ix_dosage_route; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_dosage_route ON dosage USING btree (route);


--
-- Name: ix_excipient_name; Type: INDEX; Schema: public; Owner: excipients
--

CREATE UNIQUE INDEX ix_excipient_name ON excipient USING btree (name);


--
-- Name: ix_excipient_name_text; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_excipient_name_text ON excipient USING gist (to_tsvector('english'::regconfig, (name)::text));


--
-- Name: ix_excipient_token; Type: INDEX; Schema: public; Owner: excipients
--

CREATE UNIQUE INDEX ix_excipient_token ON excipient USING btree (token);


--
-- Name: ix_mol_excipient_morganbv_fp; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_mol_excipient_morganbv_fp ON mol_excipient USING gist (morganbv_fp(smiles, 2));


--
-- Name: ix_mol_excipient_structure; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_mol_excipient_structure ON mol_excipient USING gist (smiles);


--
-- Name: ix_molecular_excipient_zinc_cache; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_molecular_excipient_zinc_cache ON mol_excipient USING gin (zinc_cache);


--
-- Name: ix_molecular_excipient_zinc_sub_ids; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_molecular_excipient_zinc_sub_ids ON mol_excipient USING gist (zinc_sub_ids);


--
-- Name: ix_non_excipient_reason; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_non_excipient_reason ON non_excipient USING btree (reason);


--
-- Name: ix_synonym_excipient_fk; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_synonym_excipient_fk ON synonym USING btree (excipient_fk);


--
-- Name: ix_synonym_kind; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_synonym_kind ON synonym USING btree (kind);


--
-- Name: ix_synonym_value; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_synonym_value ON synonym USING btree (value);


--
-- Name: ix_synonym_value_ts; Type: INDEX; Schema: public; Owner: excipients
--

CREATE INDEX ix_synonym_value_ts ON synonym USING gist (to_tsvector('english'::regconfig, (value)::text));


--
-- Name: dosage_excipient_fk_fkey; Type: FK CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY dosage
    ADD CONSTRAINT dosage_excipient_fk_fkey FOREIGN KEY (excipient_fk) REFERENCES excipient(excipient_id);


--
-- Name: mol_excipient_excipient_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY mol_excipient
    ADD CONSTRAINT mol_excipient_excipient_id_fkey FOREIGN KEY (excipient_id) REFERENCES excipient(excipient_id);


--
-- Name: non_excipient_excipient_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY non_excipient
    ADD CONSTRAINT non_excipient_excipient_id_fkey FOREIGN KEY (excipient_id) REFERENCES mol_excipient(excipient_id);


--
-- Name: synonym_excipient_fk_fkey; Type: FK CONSTRAINT; Schema: public; Owner: excipients
--

ALTER TABLE ONLY synonym
    ADD CONSTRAINT synonym_excipient_fk_fkey FOREIGN KEY (excipient_fk) REFERENCES excipient(excipient_id);


--
-- Name: public; Type: ACL; Schema: -; Owner: postgres
--

REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM postgres;
GRANT ALL ON SCHEMA public TO postgres;
GRANT ALL ON SCHEMA public TO PUBLIC;


--
-- PostgreSQL database dump complete
--

