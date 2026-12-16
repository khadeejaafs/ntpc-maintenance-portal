-- NTPC Equipment Maintenance Portal: database structure
-- Contains table definitions and the department list only. No users, passwords or plant data.
-- Usage:  mysql -u root -p < schema.sql

CREATE DATABASE IF NOT EXISTS NTPC;
USE NTPC;

-- departments
CREATE TABLE IF NOT EXISTS `departments` (
  `dept_id` int NOT NULL AUTO_INCREMENT,
  `dept_name` varchar(100) NOT NULL,
  `description` varchar(200) DEFAULT NULL,
  `status` enum('Active','Inactive') DEFAULT 'Active',
  PRIMARY KEY (`dept_id`),
  UNIQUE KEY `dept_name` (`dept_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- users
CREATE TABLE IF NOT EXISTS `users` (
  `user_id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(100) NOT NULL,
  `email` varchar(100) NOT NULL,
  `password` varchar(150) NOT NULL,
  `role` enum('Admin','Inspector','Maintenance Engineer','Plant Manager') NOT NULL,
  `dept_id` int NOT NULL,
  `designation` varchar(150) DEFAULT NULL,
  `status` enum('Active','Inactive') DEFAULT 'Active',
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`user_id`),
  UNIQUE KEY `email` (`email`),
  KEY `idx_users_role` (`role`),
  KEY `idx_users_department` (`dept_id`),
  CONSTRAINT `fk_users_department` FOREIGN KEY (`dept_id`) REFERENCES `departments` (`dept_id`) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- equipments
CREATE TABLE IF NOT EXISTS `equipments` (
  `equip_id` int NOT NULL AUTO_INCREMENT,
  `equip_code` varchar(50) NOT NULL,
  `equip_name` varchar(150) NOT NULL,
  `equip_type` varchar(100) NOT NULL,
  `dept_id` int NOT NULL,
  `manufacturer` varchar(100) DEFAULT NULL,
  `installation_date` date DEFAULT NULL,
  `last_inspection_date` date DEFAULT NULL,
  `location` varchar(150) DEFAULT NULL,
  `status` enum('Active','Inactive','Under Maintenance') DEFAULT 'Active',
  `qr_code_path` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`equip_id`),
  UNIQUE KEY `equip_code` (`equip_code`),
  KEY `idx_equipment_department` (`dept_id`),
  KEY `idx_equipment_type` (`equip_type`),
  KEY `idx_equipment_status` (`status`),
  CONSTRAINT `fk_equipment_department` FOREIGN KEY (`dept_id`) REFERENCES `departments` (`dept_id`) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- equipments_parameter
CREATE TABLE IF NOT EXISTS `equipments_parameter` (
  `limit_id` int NOT NULL AUTO_INCREMENT,
  `equip_id` int NOT NULL,
  `parameter_name` varchar(50) NOT NULL,
  `min_value` decimal(10,2) NOT NULL,
  `max_value` decimal(10,2) NOT NULL,
  `unit` varchar(20) NOT NULL,
  PRIMARY KEY (`limit_id`),
  UNIQUE KEY `uk_equipment_parameter` (`equip_id`,`parameter_name`),
  CONSTRAINT `fk_parameter_equipment` FOREIGN KEY (`equip_id`) REFERENCES `equipments` (`equip_id`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- inspection
CREATE TABLE IF NOT EXISTS `inspection` (
  `inspection_id` int NOT NULL AUTO_INCREMENT,
  `equip_id` int NOT NULL,
  `user_id` int NOT NULL,
  `inspection_date` date NOT NULL,
  `inspection_time` time NOT NULL,
  `temperature` decimal(5,2) DEFAULT NULL,
  `temperature_status` enum('Normal','Abnormal') DEFAULT NULL,
  `pressure` decimal(5,2) DEFAULT NULL,
  `pressure_status` enum('Normal','Abnormal') DEFAULT NULL,
  `vibration` decimal(5,2) DEFAULT NULL,
  `vibration_status` enum('Normal','Abnormal') DEFAULT NULL,
  `current` decimal(6,2) DEFAULT NULL,
  `current_status` enum('Normal','Abnormal') DEFAULT NULL,
  `voltage` decimal(6,2) DEFAULT NULL,
  `voltage_status` enum('Normal','Abnormal') DEFAULT NULL,
  `oil_level` decimal(6,2) DEFAULT NULL,
  `oil_level_status` enum('Normal','Abnormal') DEFAULT NULL,
  `oil_leakage` enum('Yes','No') DEFAULT 'No',
  `water_leakage` enum('Yes','No') DEFAULT 'No',
  `rust` enum('Yes','No') DEFAULT 'No',
  `abnormal_noise` enum('Yes','No') DEFAULT 'No',
  `smoke` enum('Yes','No') DEFAULT 'No',
  `loose_bolts` enum('Yes','No') DEFAULT 'No',
  `physical_damage` enum('Yes','No') DEFAULT 'No',
  `overall_status` enum('Normal','Warning','Critical') NOT NULL,
  `health_score` decimal(5,2) DEFAULT NULL,
  `remarks` text,
  PRIMARY KEY (`inspection_id`),
  KEY `idx_inspection_equipment` (`equip_id`),
  KEY `idx_inspection_engineer` (`user_id`),
  CONSTRAINT `fk_inspection_engineer` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT `fk_inspection_equipment` FOREIGN KEY (`equip_id`) REFERENCES `equipments` (`equip_id`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- inspection_images
CREATE TABLE IF NOT EXISTS `inspection_images` (
  `image_id` int NOT NULL AUTO_INCREMENT,
  `inspection_id` int NOT NULL,
  `image_path` varchar(255) NOT NULL,
  `uploaded_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`image_id`),
  KEY `idx_image_inspection` (`inspection_id`),
  CONSTRAINT `fk_image_inspection` FOREIGN KEY (`inspection_id`) REFERENCES `inspection` (`inspection_id`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- fault_reports
CREATE TABLE IF NOT EXISTS `fault_reports` (
  `fault_id` int NOT NULL AUTO_INCREMENT,
  `inspection_id` int NOT NULL,
  `equip_id` int NOT NULL,
  `user_id` int NOT NULL,
  `fault_type` varchar(150) NOT NULL,
  `severity` enum('Low','Medium','High') NOT NULL,
  `status` enum('Open','In Progress','Closed') DEFAULT 'Open',
  `reported_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `action_taken` text,
  PRIMARY KEY (`fault_id`),
  KEY `fk_fault_inspection` (`inspection_id`),
  KEY `fk_fault_reported_by` (`user_id`),
  KEY `idx_fault_equipment` (`equip_id`),
  KEY `idx_fault_status` (`status`),
  KEY `idx_fault_severity` (`severity`),
  KEY `idx_fault_reported_date` (`reported_at`),
  CONSTRAINT `fk_fault_equipment` FOREIGN KEY (`equip_id`) REFERENCES `equipments` (`equip_id`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_fault_inspection` FOREIGN KEY (`inspection_id`) REFERENCES `inspection` (`inspection_id`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_fault_reported_by` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- maintenance_recommendation
CREATE TABLE IF NOT EXISTS `maintenance_recommendation` (
  `recommendation_id` int NOT NULL AUTO_INCREMENT,
  `inspection_id` int NOT NULL,
  `equip_id` int NOT NULL,
  `recommendation_text` text NOT NULL,
  `priority` enum('Low','Medium','High') DEFAULT 'Medium',
  `status` enum('Pending','Accepted','Completed','Rejected') DEFAULT 'Pending',
  `generated_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`recommendation_id`),
  KEY `fk_recommendation_inspection` (`inspection_id`),
  KEY `fk_recommendation_equipment` (`equip_id`),
  CONSTRAINT `fk_recommendation_equipment` FOREIGN KEY (`equip_id`) REFERENCES `equipments` (`equip_id`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_recommendation_inspection` FOREIGN KEY (`inspection_id`) REFERENCES `inspection` (`inspection_id`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- maintenance_records
CREATE TABLE IF NOT EXISTS `maintenance_records` (
  `maintenance_id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `fault_id` int NOT NULL,
  `equip_id` int DEFAULT NULL,
  `maintenance_date` date NOT NULL,
  `repair_action` text NOT NULL,
  `status` enum('Pending','In Progress','Completed') DEFAULT 'Pending',
  `next_maintenance_date` date DEFAULT NULL,
  `remarks` text,
  PRIMARY KEY (`maintenance_id`),
  KEY `idx_maintenance_fault` (`fault_id`),
  KEY `idx_maintenance_engineer` (`user_id`),
  KEY `idx_maintenance_status` (`status`),
  KEY `fk_equipment_id` (`equip_id`),
  CONSTRAINT `fk_equipment_id` FOREIGN KEY (`equip_id`) REFERENCES `equipments` (`equip_id`),
  CONSTRAINT `fk_maintenance_engineer` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT `fk_maintenance_fault` FOREIGN KEY (`fault_id`) REFERENCES `fault_reports` (`fault_id`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Departments
INSERT IGNORE INTO departments (dept_name, description, status) VALUES
  ('Mechanical', 'Mechanical Department', 'Active'),
  ('Electrical', 'Electrical Department', 'Active'),
  ('Control & Instrumentation', 'Control and Instrumentation', 'Active'),
  ('Operation', 'Plant Operation Department', 'Active'),
  ('Safety', 'Safety Department', 'Active'),
  ('Civil', 'Civil Department', 'Active'),
  ('IT', 'Information Technology', 'Active');

-- First Admin account (sign-up cannot create Admins). Change the email and password before running,
-- then remove the leading '-- ' from the next two lines.
-- INSERT INTO users (name, email, password, role, dept_id, designation, status)
-- VALUES ('Admin', 'admin@example.com', 'change_this_password', 'Admin', 1, 'Administrator', 'Active');
