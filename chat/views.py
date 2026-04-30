from rest_framework import views, status, response
from .models import Conversation
from .serializers import ConversationSerializer

class ChatHistoryView(views.APIView):
    def get(self, request):
        email = request.query_params.get('email')
        if not email:
            return response.Response({"error": "Email is required"}, status=status.HTTP_400_BAD_REQUEST)
        
        conversations = Conversation.objects.filter(user_email=email).order_by('-timestamp')
        serializer = ConversationSerializer(conversations, many=True)
        return response.Response(serializer.data)

    def post(self, request):
        data = request.data
        email = data.get('user_email')
        conv_id = data.get('conversation_id')
        
        if not email or not conv_id:
            return response.Response({"error": "Email and conversation_id are required"}, status=status.HTTP_400_BAD_REQUEST)
        
        conversation, created = Conversation.objects.update_or_create(
            user_email=email,
            conversation_id=conv_id,
            defaults={
                'title': data.get('title', 'New Conversation'),
                'messages': data.get('messages', []),
                'timestamp': data.get('timestamp', 0)
            }
        )
        
        serializer = ConversationSerializer(conversation)
        return response.Response(serializer.data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

class DeleteChatView(views.APIView):
    def delete(self, request, conv_id):
        email = request.query_params.get('email')
        if not email:
            return response.Response({"error": "Email is required"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            conversation = Conversation.objects.get(user_email=email, conversation_id=conv_id)
            conversation.delete()
            return response.Response(status=status.HTTP_204_NO_CONTENT)
        except Conversation.DoesNotExist:
            return response.Response({"error": "Conversation not found"}, status=status.HTTP_404_NOT_FOUND)
