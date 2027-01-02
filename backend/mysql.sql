-- MySQL 8.4 / InnoDB. Millisecond timestamps must remain BIGINT.
CREATE TABLE IF NOT EXISTS write_guard (id INT PRIMARY KEY);
INSERT IGNORE INTO write_guard VALUES (1);
CREATE TABLE IF NOT EXISTS docs (
 kind VARCHAR(32), id VARCHAR(191), title TEXT, version BIGINT, stamp BIGINT, body LONGBLOB,
 PRIMARY KEY(kind,id), INDEX(stamp));
CREATE TABLE IF NOT EXISTS files (digest CHAR(64) PRIMARY KEY, ext VARCHAR(16), body LONGBLOB);
CREATE TABLE IF NOT EXISTS assets (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, project VARCHAR(191),sku VARCHAR(191),kind VARCHAR(32),
 title TEXT,digest CHAR(64),stamp BIGINT,fav INT DEFAULT 0,
 UNIQUE(project,sku,kind,digest), INDEX project_assets(project,stamp));
CREATE TABLE IF NOT EXISTS case_pairs (
 a CHAR(32) PRIMARY KEY,b CHAR(32) UNIQUE,rowid BIGINT UNIQUE AUTO_INCREMENT INVISIBLE);
CREATE TABLE IF NOT EXISTS jobs (
 id CHAR(32) PRIMARY KEY,project VARCHAR(191),title TEXT,status VARCHAR(32),created BIGINT,started BIGINT,
 ended BIGINT,total INT,workers INT,detail VARCHAR(1024) DEFAULT '',snapshot LONGBLOB,external INT,
 rowid BIGINT UNIQUE AUTO_INCREMENT INVISIBLE, INDEX(status,created),INDEX(project,created),INDEX(created));
CREATE TABLE IF NOT EXISTS review_events (
 job CHAR(32),idx INT,node VARCHAR(191),seq INT,state VARCHAR(32),payload LONGBLOB,
 PRIMARY KEY(job,idx,node,seq));
CREATE TABLE IF NOT EXISTS stages (
 job CHAR(32),idx INT,node VARCHAR(191),sku VARCHAR(191),title TEXT,status VARCHAR(32),start BIGINT,end BIGINT,
 ins LONGBLOB,outs LONGBLOB,err TEXT DEFAULT (''),rowid BIGINT UNIQUE AUTO_INCREMENT INVISIBLE,
 PRIMARY KEY(job,idx,node),INDEX stage_status(job,status));
CREATE TABLE IF NOT EXISTS timers (
 id CHAR(32) PRIMARY KEY,title TEXT,spec LONGBLOB,workers INT,frequency VARCHAR(24),minutes INT,due BIGINT,
 enabled INT,external INT,requires TEXT,lastjob VARCHAR(64),stamp BIGINT, INDEX(enabled,due));
CREATE TABLE IF NOT EXISTS lineage (job CHAR(32) PRIMARY KEY,parent VARCHAR(64),timer VARCHAR(64),reused INT);
CREATE TABLE IF NOT EXISTS reused (job CHAR(32),idx INT,node VARCHAR(191),PRIMARY KEY(job,idx,node));
CREATE TABLE IF NOT EXISTS prices (model VARCHAR(255) PRIMARY KEY,pin DOUBLE,pout DOUBLE,pimg DOUBLE);
CREATE TABLE IF NOT EXISTS meter (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,created BIGINT,job VARCHAR(64),idx INT,node VARCHAR(191),sku VARCHAR(191),
 model VARCHAR(255),kind VARCHAR(32),status VARCHAR(32),tin BIGINT,tout BIGINT,images BIGINT,usd DOUBLE,
 pin DOUBLE,pout DOUBLE,pimg DOUBLE,INDEX meter_job(job,idx,node));
CREATE TABLE IF NOT EXISTS hooks (
 id VARCHAR(64) PRIMARY KEY,title TEXT,spec LONGBLOB,workers INT,external INT,digest CHAR(64),created BIGINT);
CREATE TABLE IF NOT EXISTS events (
 hook VARCHAR(64),event VARCHAR(128),job CHAR(32),PRIMARY KEY(hook,event),INDEX event_job(job));
CREATE TABLE IF NOT EXISTS versions (
 id VARCHAR(64) PRIMARY KEY,project VARCHAR(191),title TEXT,graph LONGBLOB,created BIGINT);
CREATE TABLE IF NOT EXISTS attempts (
 job CHAR(32),idx INT,node VARCHAR(191),num INT,err TEXT,created BIGINT,INDEX attempt_job(job,idx,node));
CREATE TABLE IF NOT EXISTS agent_memory (
 project VARCHAR(191),sku VARCHAR(191),slot VARCHAR(191),body MEDIUMTEXT,updated BIGINT,job VARCHAR(64),
 PRIMARY KEY(project,sku,slot));
CREATE TABLE IF NOT EXISTS live_events (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,job CHAR(32),idx INT,node VARCHAR(191),attempt INT,kind VARCHAR(64),
 label TEXT,tool TEXT,start BIGINT,end BIGINT,status VARCHAR(32),INDEX event_scope(job,idx,id));
CREATE TABLE IF NOT EXISTS vault (id CHAR(32) PRIMARY KEY,name VARCHAR(255) UNIQUE,site TEXT,secret MEDIUMBLOB);
CREATE TABLE IF NOT EXISTS accounts (
 id CHAR(32) PRIMARY KEY,username VARCHAR(40) CHARACTER SET ascii COLLATE ascii_general_ci UNIQUE NOT NULL,
 role VARCHAR(24) NOT NULL,active INT NOT NULL DEFAULT 1,salt VARBINARY(16) NOT NULL,verifier VARBINARY(32) NOT NULL,
 created BIGINT NOT NULL,rowid BIGINT UNIQUE AUTO_INCREMENT INVISIBLE);
CREATE TABLE IF NOT EXISTS sessions (
 jti CHAR(32) PRIMARY KEY,uid CHAR(32) NOT NULL,expires BIGINT NOT NULL,INDEX sessions_uid(uid),
 FOREIGN KEY(uid) REFERENCES accounts(id));
CREATE TABLE IF NOT EXISTS audit_events (
 id BIGINT PRIMARY KEY AUTO_INCREMENT,stamp BIGINT,trace CHAR(32) UNIQUE,actor VARCHAR(64),
 role VARCHAR(24),action VARCHAR(160),target VARCHAR(64),method VARCHAR(12),status INT,
 elapsed BIGINT,INDEX audit_actor(actor,id));
