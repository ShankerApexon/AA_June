import boto3
from botocore.exceptions import ClientError


def get_domain_info(domain_name):
    try:
        client = boto3.client("opensearch", region_name="ap-south-1")
        response = client.describe_domain(DomainName=domain_name)
        domain_status = response["DomainStatus"]
        print(f"📋 Domain Information: {domain_name}")
        print(f"   Status: {domain_status['Processing']}")
        print(f"   Engine: {domain_status['EngineVersion']}")
        print(f"   Endpoint: {domain_status.get('Endpoint', 'N/A')}")
        if "VPCOptions" in domain_status:
            vpc_options = domain_status["VPCOptions"]
            print(f"   VPC ID: {vpc_options.get('VPCId', 'N/A')}")
            print(f"   Subnet IDs: {vpc_options.get('SubnetIds', [])}")
            print(f"   Security Groups: {vpc_options.get('SecurityGroupIds', [])}")
        else:
            print("   VPC Configuration: Not configured")
        return domain_status
    except ClientError as e:
        print(f"❌ Error getting domain info: {e}")
        return None


def get_vpc_security_groups(vpc_id):
    try:
        ec2_client = boto3.client("ec2", region_name="ap-south-1")
        response = ec2_client.describe_security_groups(
            Filters=[{"Name": "vpc-id", "Values": [vpc_id]}]
        )
        print(f"\n🔒 Security Groups in VPC {vpc_id}:")
        for sg in response["SecurityGroups"]:
            print(f"   - {sg['GroupName']} ({sg['GroupId']})")
            print(f"     Description: {sg['Description']}")
            for rule in sg["IpPermissions"]:
                if rule.get("FromPort") == 443:
                    print(f"     HTTPS (443): {rule.get('IpRanges', [])}")
        return response["SecurityGroups"]
    except Exception as e:
        print(f"❌ Error getting security groups: {e}")
        return []


def create_security_group_for_opensearch(vpc_id):
    try:
        ec2_client = boto3.client("ec2", region_name="ap-south-1")
        response = ec2_client.create_security_group(
            GroupName="opensearch-public-access",
            Description="Security group for OpenSearch public access",
            VpcId=vpc_id,
        )
        security_group_id = response["GroupId"]
        print(f"✅ Created security group: {security_group_id}")
        ec2_client.authorize_security_group_ingress(
            GroupId=security_group_id,
            IpPermissions=[
                {
                    "IpProtocol": "tcp",
                    "FromPort": 443,
                    "ToPort": 443,
                    "IpRanges": [
                        {
                            "CidrIp": "0.0.0.0/0",
                            "Description": "HTTPS access from anywhere",
                        }
                    ],
                }
            ],
        )
        print("✅ Added HTTPS (443) rule for 0.0.0.0/0")
        return security_group_id
    except ClientError as e:
        if e.response["Error"]["Code"] == "InvalidGroup.Duplicate":
            print("⚠️ Security group 'opensearch-public-access' already exists")
            response = ec2_client.describe_security_groups(
                Filters=[
                    {"Name": "group-name", "Values": ["opensearch-public-access"]},
                    {"Name": "vpc-id", "Values": [vpc_id]},
                ]
            )
            if response["SecurityGroups"]:
                return response["SecurityGroups"][0]["GroupId"]
        else:
            print(f"❌ Error creating security group: {e}")
            return None
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return None


def update_domain_security_groups(domain_name, security_group_id):
    try:
        client = boto3.client("opensearch", region_name="ap-south-1")
        domain_info = client.describe_domain(DomainName=domain_name)
        current_config = domain_info["DomainStatus"]
        update_config = {
            "DomainName": domain_name,
            "VPCOptions": {
                "SecurityGroupIds": [security_group_id],
                "SubnetIds": current_config["VPCOptions"]["SubnetIds"],
            },
        }
        print("🔄 Updating domain security groups...")
        print(f"   Adding security group: {security_group_id}")
        response = client.update_domain(**update_config)
        print("✅ Domain update initiated!")
        print(f"   Status: {response['DomainStatus']['Processing']}")
        return True
    except Exception as e:
        print(f"❌ Error updating domain: {e}")
        return False


def check_domain_accessibility(domain_name):
    try:
        import requests

        client = boto3.client("opensearch", region_name="ap-south-1")
        response = client.describe_domain(DomainName=domain_name)
        endpoint = response["DomainStatus"]["Endpoint"]
        print("\n🔍 Testing domain accessibility...")
        print(f"   Endpoint: {endpoint}")
        test_url = f"https://{endpoint}"
        response = requests.get(test_url, timeout=10, verify=False)
        if response.status_code == 200:
            print("✅ Domain is accessible!")
            return True
        else:
            print(f"❌ Domain returned status: {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Domain accessibility test failed: {e}")
        return False


def main():
    domain_name = "test-cases-vector1"
    print("🔧 Configuring VPC Access for OpenSearch")
    print("=" * 50)
    print("📋 Step 1: Getting domain information...")
    domain_info = get_domain_info(domain_name)
    if not domain_info:
        print("❌ Could not get domain information")
        return
    if "VPCOptions" not in domain_info:
        print("❌ Domain is not in VPC. This script is for VPC-configured domains.")
        return
    vpc_id = domain_info["VPCOptions"]["VPCId"]
    print(f"✅ Domain is in VPC: {vpc_id}")
    print("\n📋 Step 2: Checking current security groups...")
    security_groups = get_vpc_security_groups(vpc_id)
    print("\n📋 Step 3: Creating security group for public access...")
    security_group_id = create_security_group_for_opensearch(vpc_id)
    if not security_group_id:
        print("❌ Could not create security group")
        return
    print("\n📋 Step 4: Updating domain security groups...")
    if update_domain_security_groups(domain_name, security_group_id):
        print("✅ Domain security groups updated!")
    else:
        print("❌ Failed to update domain security groups")
        return
    print("\n⏳ Step 5: Waiting for domain update to complete...")
    print("This may take 5-10 minutes.")
    print("You can check the status in AWS Console → OpenSearch Service")
    print("\n📋 Next Steps:")
    print("1. Wait for domain update to complete")
    print("2. Test the connection: python test_opensearch_connectivity.py")
    print("3. Run the full test: python test_aws_setup.py")
    print("\n🔍 To monitor progress:")
    print(f"   AWS Console → OpenSearch Service → {domain_name}")


if __name__ == "__main__":
    main()
