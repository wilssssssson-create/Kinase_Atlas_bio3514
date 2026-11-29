CREATE TABLE atlas_snapshot (
    batch_id bigint PRIMARY KEY REFERENCES import_batch(id),
    fingerprint text NOT NULL CHECK (fingerprint ~ '^[a-f0-9]{64}$'),
    retrieved_at timestamptz NOT NULL,
    sources jsonb NOT NULL CHECK (jsonb_typeof(sources) = 'object')
);

CREATE TABLE atlas_chromosome (
    batch_id bigint NOT NULL REFERENCES atlas_snapshot(batch_id) ON DELETE CASCADE,
    chromosome text NOT NULL,
    length_bp integer NOT NULL CHECK (length_bp > 0),
    PRIMARY KEY (batch_id, chromosome)
);

CREATE TABLE gene_locus (
    batch_id bigint NOT NULL,
    gene_id bigint NOT NULL REFERENCES gene(id),
    ensembl_id text NOT NULL CHECK (ensembl_id ~ '^ENSG[0-9]+$'),
    chromosome text NOT NULL,
    start_bp integer NOT NULL CHECK (start_bp > 0),
    end_bp integer NOT NULL CHECK (end_bp >= start_bp),
    strand smallint NOT NULL CHECK (strand IN (-1, 1)),
    cytoband text,
    transcript text CHECK (transcript ~ '^ENST[0-9]+(\.[0-9]+)?$'),
    PRIMARY KEY (batch_id, gene_id),
    UNIQUE (batch_id, ensembl_id),
    FOREIGN KEY (batch_id, chromosome) REFERENCES atlas_chromosome(batch_id, chromosome) ON DELETE CASCADE
);

CREATE TABLE gene_exon (
    batch_id bigint NOT NULL,
    gene_id bigint NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    start_bp integer NOT NULL CHECK (start_bp > 0),
    end_bp integer NOT NULL CHECK (end_bp >= start_bp),
    PRIMARY KEY (batch_id, gene_id, ordinal),
    FOREIGN KEY (batch_id, gene_id) REFERENCES gene_locus(batch_id, gene_id) ON DELETE CASCADE
);

CREATE TABLE protein_profile (
    batch_id bigint NOT NULL REFERENCES atlas_snapshot(batch_id) ON DELETE CASCADE,
    accession text NOT NULL REFERENCES protein(accession),
    length_aa integer NOT NULL CHECK (length_aa > 0),
    sequence_sha256 text NOT NULL CHECK (sequence_sha256 ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY (batch_id, accession)
);

CREATE TABLE protein_feature (
    batch_id bigint NOT NULL,
    accession text NOT NULL,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    kind text NOT NULL CHECK (kind IN ('domain', 'region', 'transmembrane', 'active', 'binding', 'site', 'modified')),
    start_aa integer NOT NULL CHECK (start_aa > 0),
    end_aa integer NOT NULL CHECK (end_aa >= start_aa),
    description text,
    ligand text,
    evidences jsonb NOT NULL CHECK (jsonb_typeof(evidences) = 'array'),
    PRIMARY KEY (batch_id, accession, ordinal),
    FOREIGN KEY (batch_id, accession) REFERENCES protein_profile(batch_id, accession) ON DELETE CASCADE
);

CREATE TABLE protein_model (
    batch_id bigint NOT NULL,
    accession text NOT NULL,
    model_id text NOT NULL CHECK (model_id = 'AF-' || accession || '-F1'),
    version integer NOT NULL CHECK (version > 0),
    mean_plddt double precision CHECK (mean_plddt BETWEEN 0 AND 100),
    file_name text NOT NULL CHECK (file_name = model_id || '-model_v' || version::text || '.pdb.gz'),
    source_url text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    PRIMARY KEY (batch_id, accession),
    FOREIGN KEY (batch_id, accession) REFERENCES protein_profile(batch_id, accession) ON DELETE CASCADE
);
