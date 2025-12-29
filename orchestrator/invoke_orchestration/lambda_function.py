"""
Lambda function to invoke Step Functions state machine from SQS messages.

This Lambda is triggered by SQS queue messages and starts a Step Functions
execution with the message body as input.

Environment Variables:
    STATE_MACHINE_ARN: ARN of the Step Functions state machine to invoke
"""

import json
import logging
import os
import sys
from typing import Any, Dict, List

import boto3
from botocore.exceptions import ClientError

# Configure logging
logging.basicConfig(
    level=logging.INFO, 
    stream=sys.stdout, 
    force=True, 
    format="%(asctime)s %(levelname)s %(name)s - %(message)s"
)
logger = logging.getLogger(__name__)


# Environment variables
STATE_MACHINE_ARN = os.environ.get('STATE_MACHINE_ARN')

# AWS clients
sfn_client = boto3.client('stepfunctions')


def invoke_step_function(execution_name: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Invoke Step Functions state machine with given input.

    Args:
        execution_name: Name for the execution (must be unique)
        input_data: Input data for the state machine

    Returns:
        Response from Step Functions start_execution API

    Raises:
        ClientError: If Step Functions invocation fails
    """
    try:
        response = sfn_client.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            name=execution_name,
            input=json.dumps(input_data)
        )

        logger.info(
            f"Started Step Functions execution: {response['executionArn']}"
        )

        return {
            'execution_arn': response['executionArn'],
            'start_date': response['startDate'].isoformat()
        }

    except ClientError as e:
        logger.error(
            f"Failed to start Step Functions execution: {str(e)}",
            exc_info=True
        )
        raise


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for SQS trigger that invokes Step Functions.

    Args:
        event: SQS event containing Records array
        context: Lambda context object

    Returns:
        Dict with processing results for each message
    """
    logger.info(f"Received event with {len(event.get('Records', []))} messages")

    if not STATE_MACHINE_ARN:
        logger.error("STATE_MACHINE_ARN environment variable not set")
        raise ValueError("STATE_MACHINE_ARN environment variable is required")

    results = []

    for record in event.get('Records', []):
        try:
            # Parse SQS message body
            message_body = json.loads(record['body'])
            message_id = record['messageId']

            logger.info(f"Processing message {message_id}: {message_body}")

            # Use document_id as execution name if available, otherwise use message_id
            execution_name = message_body.get('document_id', message_id)
            # Execution names must be valid (alphanumeric, hyphens, underscores)
            execution_name = execution_name.replace('_', '-')

            # Invoke Step Functions with the entire message body as input
            execution_info = invoke_step_function(
                execution_name=execution_name,
                input_data=message_body
            )

            results.append({
                'message_id': message_id,
                'status': 'success',
                'execution_arn': execution_info['execution_arn'],
                'start_date': execution_info['start_date']
            })

            logger.info(
                f"Successfully invoked Step Functions for message {message_id}"
            )

        except json.JSONDecodeError as e:
            logger.error(
                f"Failed to parse message body: {str(e)}",
                exc_info=True
            )
            results.append({
                'message_id': record.get('messageId', 'unknown'),
                'status': 'failed',
                'error': f'Invalid JSON: {str(e)}'
            })

        except Exception as e:
            logger.error(
                f"Failed to process message: {str(e)}",
                exc_info=True
            )
            results.append({
                'message_id': record.get('messageId', 'unknown'),
                'status': 'failed',
                'error': str(e)
            })

    return {
        'statusCode': 200,
        'body': json.dumps({
            'processed': len(results),
            'results': results
        })
    }
