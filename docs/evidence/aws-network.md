# AWS network (R2 VPC, R7 AWS CLI)

**Type of evidence:** measured. Created by `scripts/aws/01-network.sh`, read back by `scripts/aws/02-inspect-network.sh` on 2026-12-05 17:43 (region us-east-1). The admin IP is partly masked.

| Element | Design |
|---|---|
| VPC | 10.0.0.0/16, DNS hostnames on |
| Public subnet | 10.0.1.0/24 in us-east-1a; route 0.0.0.0/0 → Internet Gateway; public IP on launch |
| Private subnet | 10.0.2.0/24 in us-east-1a; local route only (no Internet Gateway, no NAT Gateway) |
| Security group | 443 and 80 from anywhere; 22 from the admin IP /32 only; no database port |

### VPC

```
$ aws ec2 describe-vpcs --vpc-ids vpc-07cc49e21546f0d58 --query Vpcs[].{VpcId:VpcId,Cidr:CidrBlock,State:State,Name:Tags[?Key==`Name`]|[0].Value} --output table
----------------------------------------------------------------------
|                            DescribeVpcs                            |
+-------------+--------------+------------+--------------------------+
|    Cidr     |    Name      |   State    |          VpcId           |
+-------------+--------------+------------+--------------------------+
|  10.0.0.0/16|  lablend-vpc |  available |  vpc-07cc49e21546f0d58   |
+-------------+--------------+------------+--------------------------+
```

### Subnets

```
$ aws ec2 describe-subnets --filters Name=vpc-id,Values=vpc-07cc49e21546f0d58 --query Subnets[].{Name:Tags[?Key==`Name`]|[0].Value,SubnetId:SubnetId,Cidr:CidrBlock,AZ:AvailabilityZone,PublicIpOnLaunch:MapPublicIpOnLaunch} --output table
---------------------------------------------------------------------------------------------------------
|                                            DescribeSubnets                                            |
+------------+--------------+--------------------------+-------------------+----------------------------+
|     AZ     |    Cidr      |          Name            | PublicIpOnLaunch  |         SubnetId           |
+------------+--------------+--------------------------+-------------------+----------------------------+
|  us-east-1a|  10.0.1.0/24 |  lablend-public-subnet   |  True             |  subnet-0380b500bd0eebb83  |
|  us-east-1a|  10.0.2.0/24 |  lablend-private-subnet  |  False            |  subnet-0f3b5de046f20a0fe  |
+------------+--------------+--------------------------+-------------------+----------------------------+
```

### Internet Gateway

```
$ aws ec2 describe-internet-gateways --filters Name=attachment.vpc-id,Values=vpc-07cc49e21546f0d58 --query InternetGateways[].{IgwId:InternetGatewayId,AttachedVpc:Attachments[0].VpcId,State:Attachments[0].State} --output table
-----------------------------------------------------------------
|                   DescribeInternetGateways                    |
+------------------------+-------------------------+------------+
|       AttachedVpc      |          IgwId          |   State    |
+------------------------+-------------------------+------------+
|  vpc-07cc49e21546f0d58 |  igw-0462ee219d3e2966f  |  available |
+------------------------+-------------------------+------------+
```

### Route tables (routes and subnet associations)

```
$ aws ec2 describe-route-tables --filters Name=vpc-id,Values=vpc-07cc49e21546f0d58 Name=tag:Project,Values=lablend --query RouteTables[].{Name:Tags[?Key==`Name`]|[0].Value,Subnets:join(`, `,Associations[].SubnetId),Routes:join(`; `,Routes[].join(` -> `,[DestinationCidrBlock,GatewayId]))} --output table
--------------------------------------------------------------------------------------------------------------
|                                             DescribeRouteTables                                            |
+--------------------+----------------------------------------------------------+----------------------------+
|        Name        |                         Routes                           |          Subnets           |
+--------------------+----------------------------------------------------------+----------------------------+
|  lablend-public-rt |  10.0.0.0/16-> local; 0.0.0.0/0-> igw-0462ee219d3e2966f  |  subnet-0380b500bd0eebb83  |
|  lablend-private-rt|  10.0.0.0/16-> local                                     |  subnet-0f3b5de046f20a0fe  |
+--------------------+----------------------------------------------------------+----------------------------+
```

### Security group inbound rules

```
$ aws ec2 describe-security-groups --filters Name=group-name,Values=lablend-web-sg Name=vpc-id,Values=vpc-07cc49e21546f0d58 --query SecurityGroups[0].IpPermissions[].{Port:FromPort,Protocol:IpProtocol,Source:IpRanges[0].CidrIp,Description:IpRanges[0].Description} --output table
-----------------------------------------------------------------------------------------------
|                                   DescribeSecurityGroups                                    |
+---------------------------------------------------+-------+-----------+---------------------+
|                    Description                    | Port  | Protocol  |       Source        |
+---------------------------------------------------+-------+-----------+---------------------+
|  HTTP: certificate issuance and redirect to HTTPS |  80   |  tcp      |  0.0.0.0/0          |
|  SSH from admin IP only                           |  22   |  tcp      |  105.196.x.x/32  |
|  HTTPS                                            |  443  |  tcp      |  0.0.0.0/0          |
+---------------------------------------------------+-------+-----------+---------------------+
```
