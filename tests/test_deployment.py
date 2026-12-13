"""Destructive infrastructure boundaries must hold without calling AWS."""
import importlib.util,json,pathlib,sys,unittest
from unittest.mock import MagicMock,patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('studio_aws',ROOT/'scripts/aws.py');aws=importlib.util.module_from_spec(spec);spec.loader.exec_module(aws)

class DeploymentBoundaryTests(unittest.TestCase):
 def test_wrong_account_cannot_reach_infrastructure_clients(self):
  session=MagicMock();session.client.return_value.get_caller_identity.return_value={'Account':'111111111111'}
  argv=['aws.py','destroy','--profile','test','--region','us-east-1','--account-id','222222222222','--purge-data','--confirm-stack','sky-drama-studio']
  with patch.object(sys,'argv',argv),patch.object(aws.boto3,'Session',return_value=session):
   with self.assertRaisesRegex(RuntimeError,'account mismatch'):aws.main()
  self.assertEqual([('sts',)], [call.args for call in session.client.call_args_list])
 def test_private_origin_and_scoped_safety_stop(self):
  t=json.loads((ROOT/'infra/stack.json').read_text());r=t['Resources']
  self.assertNotIn('SecurityGroupIngress',r['Group']['Properties'])
  self.assertEqual('required',r['Instance']['Properties']['MetadataOptions']['HttpTokens'])
  self.assertTrue(r['Instance']['Properties']['BlockDeviceMappings'][0]['Ebs']['DeleteOnTermination'])
  statement=r['StopRole']['Properties']['Policies'][0]['PolicyDocument']['Statement'][0]
  self.assertEqual('ec2:StopInstances',statement['Action'])
  self.assertIn('${Instance}',statement['Resource']['Fn::Sub'])
  self.assertNotEqual('*',statement['Resource'])
  self.assertEqual('Enabled',r['Bucket']['Properties']['VersioningConfiguration']['Status'])
  self.assertTrue(all(r['Bucket']['Properties']['PublicAccessBlockConfiguration'].values()))
