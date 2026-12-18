terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.100.0"
    }
  }
  backend "s3" {}
}
variable "vpc" { type = string }
variable "subnet" { type = string }
variable "ami" { type = string }
variable "profile" { type = string }
variable "public_key" { type = string }
variable "lifetime" {
  type    = number
  default = 90
  validation {
    condition     = var.lifetime == 0 || (var.lifetime >= 30 && var.lifetime <= 180)
    error_message = "Use 30-180 minutes for a lab or explicitly select 0 for a long-lived environment."
  }
}
provider "aws" {
  region = "ap-south-1"
  default_tags {
    tags = { Project = "analytics-c2", ManagedBy = "Terraform" }
  }
}
locals {
  workers = {
    worker1 = "t3.small"
    worker2 = "t3.small"
    worker3 = "t3.micro"
    worker4 = "t3.micro"
  }
}
resource "aws_key_pair" "lab" {
  key_name   = "analytics-c2"
  public_key = var.public_key
}
resource "aws_security_group" "cluster" {
  name        = "analytics-c2"
  description = "Private K3s nodes and Jenkins. SSH travels through Session Manager."
  vpc_id      = var.vpc
  dynamic "ingress" {
    for_each = { "6443" = "tcp", "10250" = "tcp", "8472" = "udp", "30008" = "tcp", "30009" = "tcp" }
    content {
      protocol  = ingress.value
      from_port = tonumber(ingress.key)
      to_port   = tonumber(ingress.key)
      self      = true
    }
  }
  egress {
    protocol    = "-1"
    from_port   = 0
    to_port     = 0
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "aws_instance" "worker" {
  for_each                             = local.workers
  ami                                  = var.ami
  instance_type                        = each.value
  subnet_id                            = var.subnet
  vpc_security_group_ids               = [aws_security_group.cluster.id]
  associate_public_ip_address          = true
  iam_instance_profile                 = var.profile
  key_name                             = aws_key_pair.lab.key_name
  instance_initiated_shutdown_behavior = var.lifetime > 0 ? "terminate" : "stop"
  user_data_replace_on_change          = true
  user_data = <<-SH
    #!/bin/bash
    set -eu
    if [ ${var.lifetime} -gt 0 ]; then
      shutdown -P +${var.lifetime} "Analytics lab expiration"
    fi
    hostnamectl set-hostname ${each.key}
    echo '127.0.1.1 ${each.key}' >> /etc/hosts
    systemctl enable --now snap.amazon-ssm-agent.amazon-ssm-agent.service || true
  SH
  credit_specification {
    cpu_credits = "standard"
  }
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 12
    encrypted             = true
    delete_on_termination = true
  }
  metadata_options {
    http_tokens = "required"
    http_put_response_hop_limit = 1
  }
  tags = { Name = "analytics-c2-${each.key}", Worker = each.key }
}
output "nodes" {
  value = { for name, node in aws_instance.worker : name => { id = node.id, ip = node.private_ip } }
}
