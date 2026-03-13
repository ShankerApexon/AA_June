import json
import os
import sys
import time

if os.path.dirname(os.path.dirname(os.path.abspath(__file__))) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import boto3
from botocore.exceptions import ClientError


def create_public_domain():
    try:
        es_client = boto3.client("es", region_name="ap-south-1")
        domain_name = "test-cases-vector-public"
        print(f"🆕 Creating new public domain: {domain_name}")
        print("=" * 60)
        response = es_client.create_elasticsearch_domain(
            DomainName=domain_name,
            ElasticsearchVersion="OpenSearch_2.11",
            ElasticsearchClusterConfig={
                "InstanceType": "t3.small.elasticsearch",
                "InstanceCount": 1,
            },
            EBSOptions={"EBSEnabled": True, "VolumeType": "gp3", "VolumeSize": 20},
            AccessPolicies=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"AWS": "arn:aws:iam::840648909882:root"},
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
        print("✅ New public domain creation initiated!")
        print(f"   Domain Name: {response['DomainStatus']['DomainName']}")
        print(f"   Processing: {response['DomainStatus']['Processing']}")
        return response["DomainStatus"]
    except ClientError as e:
        print(f"❌ Error creating domain: {e}")
        return None


def wait_for_domain_ready(domain_name, max_wait=600):
    print(f"⏳ Waiting for domain {domain_name} to be ready...")
    es_client = boto3.client("es", region_name="ap-south-1")
    start_time = time.time()
    while time.time() - start_time < max_wait:
        try:
            response = es_client.describe_elasticsearch_domain(DomainName=domain_name)
            domain_status = response["DomainStatus"]
            if not domain_status["Processing"]:
                print("✅ Domain is ready!")
                print(f"   Endpoint: {domain_status.get('Endpoint', 'N/A')}")
                print(f"   Dashboard: {domain_status.get('Endpoint', '')}/_dashboards")
                return domain_status
            print(f"   Still processing... ({int(time.time() - start_time)}s)")
            time.sleep(30)
        except ClientError as e:
            print(f"❌ Error checking domain status: {e}")
            return None
    print("⏰ Timeout waiting for domain to be ready")
    return None


def update_config_file(endpoint):
    try:
        from postgresDB.fetch_config import get_app_config_safe
        from postgresDB.write_config import upsert_app_config
        config = get_app_config_safe()
        if "AWS" not in config:
            config["AWS"] = {}
        config["AWS"]["OpenSearchEndpoint"] = endpoint
        upsert_app_config(config)
        return True
    except Exception as e:
        print(f"Error updating config: {e}")
        return False


def main():
    print("🌐 Creating Public OpenSearch Domain")
    print("=" * 60)
    domain_status = create_public_domain()
    if not domain_status:
        return
    domain_name = domain_status["DomainName"]
    ready_status = wait_for_domain_ready(domain_name)
    if ready_status and ready_status.get("Endpoint"):
        endpoint = ready_status["Endpoint"]
        if update_config_file(endpoint):
            print("\n🎉 Success! Your OpenSearch domain is now publicly accessible!")
            print(f"   Domain: {domain_name}")
            print(f"   Endpoint: {endpoint}")
            print(f"   Dashboard: {endpoint}/_dashboards")
            print("\n📝 Next steps:")
            print("   1. Test the connection: python test_aws_setup.py")
            print("   2. Migrate data from old domain if needed")
            print("   3. Update your application to use the new endpoint")
        else:
            print("\n⚠️  Domain created but config update failed")
            print("   Manual config update needed:")
            print(f"   OpenSearch Endpoint: {endpoint}")


if __name__ == "__main__":
    main()
