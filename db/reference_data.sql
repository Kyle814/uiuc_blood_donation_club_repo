-- Reference data. Intervals follow commonly published U.S. blood-center
-- guidance; confirm against your partner's current eligibility rules each
-- semester and update here (no code change needed).

INSERT INTO blood_type (blood_type_id, abo_group, rh_factor) VALUES
 (1,'O','+'),(2,'O','-'),(3,'A','+'),(4,'A','-'),
 (5,'B','+'),(6,'B','-'),(7,'AB','+'),(8,'AB','-');

INSERT INTO donation_type (donation_type_id, name, min_interval_days, max_per_year, units_per_donation) VALUES
 (1,'Whole Blood',        56,  6, 1.0),
 (2,'Power Red',         112,  3, 2.0),
 (3,'Platelets',           7, 24, 1.0),
 (4,'Plasma',             28, 13, 1.0);

INSERT INTO affiliation (affiliation_id, name) VALUES
 (1,'Student'),(2,'Faculty'),(3,'Staff'),(4,'Community');

INSERT INTO appointment_status (status_id, name) VALUES
 (1,'Scheduled'),(2,'Attended'),(3,'No-show'),(4,'Cancelled');

INSERT INTO deferral_reason (deferral_reason_id, name, default_length_days, is_permanent) VALUES
 (1,'Low hemoglobin',        56, 0),
 (2,'Recent travel',         90, 0),
 (3,'Recent tattoo/piercing',90, 0),
 (4,'Illness / fever',        7, 0),
 (5,'Medication',            30, 0),
 (6,'Low blood pressure',     1, 0),
 (7,'Medical history',     NULL, 1);

INSERT INTO partner_org (partner_id, name) VALUES
 (1,'American Red Cross'),(2,'ImpactLife');

INSERT INTO location (location_id, name, building, capacity_per_hour) VALUES
 (1,'Illini Union Ballroom','Illini Union',12),
 (2,'ARC Gym 3','Activities and Recreation Center',10),
 (3,'Siebel Center Atrium','Siebel Center for Computer Science',8),
 (4,'ISR Multipurpose Room','Illinois Street Residence Halls',8),
 (5,'Grainger Library Lobby','Grainger Engineering Library',6);

INSERT INTO app_role (role_id, name, can_view_pii, can_edit) VALUES
 (1,'viewer',  0, 0),
 (2,'officer', 1, 1),
 (3,'admin',   1, 1);
