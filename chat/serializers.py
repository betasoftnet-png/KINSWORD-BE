from rest_framework import serializers
from .models import Conversation

class ConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ['conversation_id', 'title', 'messages', 'timestamp', 'user_email']
        extra_kwargs = {
            'user_email': {'required': False} # We will set this from the request or body
        }
