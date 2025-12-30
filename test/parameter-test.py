import boto3

session = boto3.Session(
    profile_name="team",
    region_name="ap-northeast-2"
)

ssm = session.client("ssm")

response = ssm.get_parameter(
    Name="sesac-kinesis-partition-key",
    WithDecryption=False
)

partition_key = response["Parameter"]["Value"]
print(partition_key)
print(type(partition_key))
print(partition_key+"_nice")

if partition_key == "user_id_idididid_nice":
    print('이거 유저id 맞다')
else:
    print('?????')