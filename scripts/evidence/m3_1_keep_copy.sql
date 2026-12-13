drop schema if exists m31_evidence cascade;
create schema m31_evidence;
create table m31_evidence.fct_orders as select * from core.fct_orders;
create table m31_evidence.fct_order_items as select * from core.fct_order_items;
create table m31_evidence.fct_refunds as select * from core.fct_refunds;
