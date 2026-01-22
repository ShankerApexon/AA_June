import json

import boto3
from botocore.exceptions import ClientError


def get_current_domain_config():
    try:
        es_client = boto3.client("es", region_name="ap-south-1")
        domain_name = "test-cases-vector1"
        print(f"🔍 Getting current configuration for domain: {domain_name}")
        response = es_client.describe_elasticsearch_domain(DomainName=domain_name)
        domain_config = response["DomainStatus"]
        print("📊 Current Configuration:")
        print(f"   Domain Name: {domain_config['DomainName']}")
        print(f"   Engine Version: {domain_config['ElasticsearchVersion']}")
        print(
            f"   Instance Type: {domain_config['ElasticsearchClusterConfig']['InstanceType']}"
        )
        print(
            f"   Instance Count: {domain_config['ElasticsearchClusterConfig']['InstanceCount']}"
        )
        if "VPCOptions" in domain_config:
            vpc_options = domain_config["VPCOptions"]
            print(f"   VPC ID: {vpc_options.get('VPCId', 'N/A')}")
            print(f"   Subnet IDs: {vpc_options.get('SubnetIds', [])}")
            print(f"   Security Group IDs: {vpc_options.get('SecurityGroupIds', [])}")
        else:
            print("   VPC: Not configured (already public)")
        return domain_config
    except ClientError as e:
        print(f"❌ Error getting domain configuration: {e}")
        return None


def update_domain_to_public():
    try:
        es_client = boto3.client("es", region_name="ap-south-1")
        domain_name = "test-cases-vector1"
        print(f"🔧 Updating domain {domain_name} to be publicly accessible...")
        update_config = {
            "ElasticsearchClusterConfig": {
                "InstanceType": "t3.small.search",
                "InstanceCount": 1,
            },
            "EBSOptions": {"EBSEnabled": True, "VolumeType": "gp3", "VolumeSize": 20},
            "AccessPolicies": json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"AWS": "*"},
                            "Action": "es:*",
                            "Resource": f"arn:aws:es:ap-south-1:840648909882:domain/{domain_name}/*",
                        }
                    ],
                }
            ),
            "AdvancedSecurityOptions": {"Enabled": False},
            "NodeToNodeEncryptionOptions": {"Enabled": False},
            "EncryptionAtRestOptions": {"Enabled": False},
        }
        print("📝 Updating domain configuration...")
        response = es_client.update_elasticsearch_domain_config(
            DomainName=domain_name,
            ElasticsearchClusterConfig=update_config["ElasticsearchClusterConfig"],
            EBSOptions=update_config["EBSOptions"],
            AccessPolicies=update_config["AccessPolicies"],
            AdvancedSecurityOptions=update_config["AdvancedSecurityOptions"],
            NodeToNodeEncryptionOptions=update_config["NodeToNodeEncryptionOptions"],
            EncryptionAtRestOptions=update_config["EncryptionAtRestOptions"],
        )
        print("✅ Domain update initiated successfully!")
        print(f"   Processing: {response['DomainConfig']['Processing']}")
        return True
    except ClientError as e:
        print(f"❌ Error updating domain: {e}")
        return False


def create_new_public_domain():
    try:
        es_client = boto3.client("es", region_name="ap-south-1")
        domain_name = "test-cases-vector-public"
        print(f"🆕 Creating new public domain: {domain_name}")
        response = es_client.create_elasticsearch_domain(
            DomainName=domain_name,
            ElasticsearchVersion="OpenSearch_2.11",
            ElasticsearchClusterConfig={
                "InstanceType": "t3.small.search",
                "InstanceCount": 1,
            },
            EBSOptions={"EBSEnabled": True, "VolumeType": "gp3", "VolumeSize": 20},
            AccessPolicies=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"AWS": "*"},
                            "Action": "es:*",
                            "Resource": f"arn:aws:es:ap-south-1:840648909882:domain/{domain_name}/*",
                        }
                    ],
                }
            ),
            AdvancedSecurityOptions={"Enabled": False},
            NodeToNodeEncryptionOptions={"Enabled": False},
            EncryptionAtRestOptions={"Enabled": False},
        )
        print("✅ New public domain created successfully!")
        print(f"   Domain Name: {response['DomainStatus']['DomainName']}")
        print(f"   Endpoint: {response['DomainStatus']['Endpoint']}")
        return response["DomainStatus"]
    except ClientError as e:
        print(f"❌ Error creating new domain: {e}")
        return None


def check_domain_status(domain_name):
    try:
        es_client = boto3.client("es", region_name="ap-south-1")
        response = es_client.describe_elasticsearch_domain(DomainName=domain_name)
        domain_status = response["DomainStatus"]
        print(f"📊 Domain Status: {domain_name}")
        print(f"   Status: {domain_status['Processing']}")
        print(f"   Endpoint: {domain_status.get('Endpoint', 'N/A')}")
        print(
            f"   Dashboard: {domain_status.get('Endpoint', '').replace('.es.', '.es.')}/_dashboards"
        )
        if domain_status["Processing"]:
            print("⏳ Domain is still processing. Please wait...")
        else:
            print("✅ Domain is ready!")
        return domain_status
    except ClientError as e:
        print(f"❌ Error checking domain status: {e}")
        return None


def main():
    print("🌐 Making AWS OpenSearch Publicly Available")
    print("=" * 60)
    current_config = get_current_domain_config()
    if not current_config:
        print("❌ Cannot get current domain configuration")
        return
    print("\n🔧 Options to make domain public:")
    print("1. Update existing domain (removes VPC)")
    print("2. Create new public domain")
    print("3. Check domain status")
    choice = input("\nEnter your choice (1-3): ").strip()
    if choice == "1":
        print("\n⚠️  WARNING: This will remove VPC configuration from existing domain!")
        confirm = input("Are you sure? (yes/no): ").strip().lower()
        if confirm == "yes":
            update_domain_to_public()
        else:
            print("❌ Operation cancelled")
    elif choice == "2":
        new_domain = create_new_public_domain()
        if new_domain:
            print("\n📝 Update your configuration with new endpoint:")
            print(f"   OpenSearch Endpoint: {new_domain['Endpoint']}")
            print(f"   Dashboard URL: {new_domain['Endpoint']}/_dashboards")
    elif choice == "3":
        domain_name = input("Enter domain name (default: test-cases-vector1): ").strip()
        if not domain_name:
            domain_name = "test-cases-vector1"
        check_domain_status(domain_name)
    else:
        print("❌ Invalid choice")


if __name__ == "__main__":
    main()
