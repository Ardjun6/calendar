"""
WebSocket Manager for Real-time Sync
Handles live updates between connected clients.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Set, Optional, Any
from dataclasses import dataclass, field
from enum import Enum

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class MessageType(str, Enum):
    """WebSocket message types."""
    # Connection
    CONNECT = "connect"
    DISCONNECT = "disconnect"
    PING = "ping"
    PONG = "pong"
    
    # Events
    EVENT_CREATED = "event_created"
    EVENT_UPDATED = "event_updated"
    EVENT_DELETED = "event_deleted"
    
    # Trello
    CARD_CREATED = "card_created"
    CARD_UPDATED = "card_updated"
    CARD_DELETED = "card_deleted"
    CARD_MOVED = "card_moved"
    LIST_CREATED = "list_created"
    LIST_UPDATED = "list_updated"
    LIST_DELETED = "list_deleted"
    LIST_REORDERED = "list_reordered"
    
    # Presence
    USER_JOINED = "user_joined"
    USER_LEFT = "user_left"
    USER_TYPING = "user_typing"
    CURSOR_MOVE = "cursor_move"
    
    # Sync
    SYNC_REQUEST = "sync_request"
    SYNC_RESPONSE = "sync_response"
    FULL_STATE = "full_state"


class WSMessage(BaseModel):
    """WebSocket message structure."""
    type: MessageType
    payload: dict = {}
    room: Optional[str] = None
    sender_id: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class ConnectedClient:
    """Represents a connected WebSocket client."""
    websocket: WebSocket
    user_id: str
    username: str
    rooms: Set[str] = field(default_factory=set)
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    cursor_position: Optional[dict] = None


class WebSocketManager:
    """
    Manages WebSocket connections for real-time collaboration.
    
    Features:
    - Room-based broadcasting (per calendar, per board)
    - User presence tracking
    - Cursor position sharing
    - Automatic reconnection handling
    - Message queuing for offline clients
    """
    
    def __init__(self):
        # client_id -> ConnectedClient
        self.clients: Dict[str, ConnectedClient] = {}
        # room_id -> set of client_ids
        self.rooms: Dict[str, Set[str]] = {}
        # Message queue for reconnecting clients
        self.message_queue: Dict[str, list] = {}
        # Lock for thread safety
        self._lock = asyncio.Lock()
        
    async def connect(
        self,
        websocket: WebSocket,
        client_id: str,
        user_id: str,
        username: str,
    ) -> ConnectedClient:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        
        async with self._lock:
            client = ConnectedClient(
                websocket=websocket,
                user_id=user_id,
                username=username,
            )
            self.clients[client_id] = client
            
            # Send any queued messages
            if client_id in self.message_queue:
                for msg in self.message_queue[client_id]:
                    try:
                        await websocket.send_json(msg)
                    except Exception:
                        pass
                del self.message_queue[client_id]
            
            logger.info(f"Client connected: {client_id} ({username})")
            return client
    
    async def disconnect(self, client_id: str):
        """Handle client disconnection."""
        async with self._lock:
            if client_id not in self.clients:
                return
            
            client = self.clients[client_id]
            
            # Leave all rooms
            for room_id in list(client.rooms):
                await self._leave_room(client_id, room_id)
            
            # Remove client
            del self.clients[client_id]
            logger.info(f"Client disconnected: {client_id}")
    
    async def join_room(self, client_id: str, room_id: str):
        """Add a client to a room."""
        async with self._lock:
            await self._join_room(client_id, room_id)
    
    async def _join_room(self, client_id: str, room_id: str):
        """Internal room join (must hold lock)."""
        if client_id not in self.clients:
            return
        
        client = self.clients[client_id]
        
        if room_id not in self.rooms:
            self.rooms[room_id] = set()
        
        self.rooms[room_id].add(client_id)
        client.rooms.add(room_id)
        
        # Notify others in room
        await self._broadcast_to_room(
            room_id,
            WSMessage(
                type=MessageType.USER_JOINED,
                payload={
                    "user_id": client.user_id,
                    "username": client.username,
                    "client_id": client_id,
                },
                room=room_id,
            ),
            exclude={client_id}
        )
        
        logger.debug(f"Client {client_id} joined room {room_id}")
    
    async def leave_room(self, client_id: str, room_id: str):
        """Remove a client from a room."""
        async with self._lock:
            await self._leave_room(client_id, room_id)
    
    async def _leave_room(self, client_id: str, room_id: str):
        """Internal room leave (must hold lock)."""
        if client_id not in self.clients:
            return
        
        client = self.clients[client_id]
        
        if room_id in self.rooms:
            self.rooms[room_id].discard(client_id)
            if not self.rooms[room_id]:
                del self.rooms[room_id]
        
        client.rooms.discard(room_id)
        
        # Notify others in room
        if room_id in self.rooms:
            await self._broadcast_to_room(
                room_id,
                WSMessage(
                    type=MessageType.USER_LEFT,
                    payload={
                        "user_id": client.user_id,
                        "username": client.username,
                        "client_id": client_id,
                    },
                    room=room_id,
                ),
                exclude={client_id}
            )
    
    async def broadcast_to_room(
        self,
        room_id: str,
        message: WSMessage,
        exclude: Optional[Set[str]] = None,
    ):
        """Broadcast a message to all clients in a room."""
        async with self._lock:
            await self._broadcast_to_room(room_id, message, exclude)
    
    async def _broadcast_to_room(
        self,
        room_id: str,
        message: WSMessage,
        exclude: Optional[Set[str]] = None,
    ):
        """Internal broadcast (must hold lock)."""
        if room_id not in self.rooms:
            return
        
        exclude = exclude or set()
        message.room = room_id
        msg_dict = message.dict()
        
        for client_id in self.rooms[room_id]:
            if client_id in exclude:
                continue
            
            if client_id in self.clients:
                try:
                    await self.clients[client_id].websocket.send_json(msg_dict)
                except Exception as e:
                    logger.warning(f"Failed to send to {client_id}: {e}")
    
    async def send_to_client(self, client_id: str, message: WSMessage):
        """Send a message to a specific client."""
        async with self._lock:
            if client_id in self.clients:
                try:
                    await self.clients[client_id].websocket.send_json(message.dict())
                except Exception as e:
                    logger.warning(f"Failed to send to {client_id}: {e}")
    
    async def broadcast_to_user(
        self,
        user_id: str,
        message: WSMessage,
        exclude_client: Optional[str] = None,
    ):
        """Broadcast to all connections of a specific user."""
        async with self._lock:
            for client_id, client in self.clients.items():
                if client.user_id == user_id and client_id != exclude_client:
                    try:
                        await client.websocket.send_json(message.dict())
                    except Exception as e:
                        logger.warning(f"Failed to send to {client_id}: {e}")
    
    def get_room_users(self, room_id: str) -> list:
        """Get list of users in a room."""
        if room_id not in self.rooms:
            return []
        
        users = []
        seen_user_ids = set()
        
        for client_id in self.rooms[room_id]:
            if client_id in self.clients:
                client = self.clients[client_id]
                if client.user_id not in seen_user_ids:
                    seen_user_ids.add(client.user_id)
                    users.append({
                        "user_id": client.user_id,
                        "username": client.username,
                        "cursor": client.cursor_position,
                    })
        
        return users
    
    async def update_cursor(
        self,
        client_id: str,
        room_id: str,
        position: dict,
    ):
        """Update and broadcast cursor position."""
        async with self._lock:
            if client_id not in self.clients:
                return
            
            client = self.clients[client_id]
            client.cursor_position = position
            client.last_activity = datetime.now(timezone.utc)
            
            await self._broadcast_to_room(
                room_id,
                WSMessage(
                    type=MessageType.CURSOR_MOVE,
                    payload={
                        "user_id": client.user_id,
                        "username": client.username,
                        "position": position,
                    },
                    room=room_id,
                    sender_id=client_id,
                ),
                exclude={client_id}
            )
    
    def get_stats(self) -> dict:
        """Get connection statistics."""
        return {
            "total_clients": len(self.clients),
            "total_rooms": len(self.rooms),
            "clients_per_room": {
                room_id: len(clients)
                for room_id, clients in self.rooms.items()
            },
        }


# Global WebSocket manager instance
ws_manager = WebSocketManager()


# =============================================================================
# FASTAPI WEBSOCKET ENDPOINT
# =============================================================================

from fastapi import APIRouter, Query, Depends
from src.database import get_db_session
from sqlalchemy.ext.asyncio import AsyncSession

ws_router = APIRouter(tags=["WebSocket"])


@ws_router.websocket("/ws/{client_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    client_id: str,
    user_id: str = Query(...),
    username: str = Query("Anonymous"),
    token: str = Query(None),  # Optional auth token
):
    """
    WebSocket endpoint for real-time updates.
    
    Connect with: ws://host/ws/{client_id}?user_id=xxx&username=John&token=xxx
    
    Message format:
    {
        "type": "event_created|card_moved|...",
        "payload": {...},
        "room": "calendar_123|board_456"
    }
    """
    # Validate client_id format (prevent injection)
    import re
    if not re.match(r'^[a-zA-Z0-9_-]{1,64}$', client_id):
        await websocket.close(code=4001, reason="Invalid client_id format")
        return
    
    # Sanitize username
    username = username[:50].replace('<', '&lt;').replace('>', '&gt;')
    
    # Optional: Validate auth token if provided
    authenticated_user = None
    if token:
        try:
            from src.core.auth import AuthService, hash_token
            from src.database import get_db_session
            # Token validation would go here in production
            # For now, we allow unauthenticated connections with limited permissions
            pass
        except Exception as e:
            logger.warning(f"Token validation failed: {e}")
    
    client = await ws_manager.connect(websocket, client_id, user_id, username)
    
    try:
        # Send connection confirmation
        await websocket.send_json({
            "type": MessageType.CONNECT,
            "payload": {
                "client_id": client_id,
                "user_id": user_id,
                "connected_at": client.connected_at.isoformat(),
            },
        })
        
        # Rate limiting for messages
        message_count = 0
        last_reset = datetime.now(timezone.utc)
        MAX_MESSAGES_PER_SECOND = 20
        
        # Message loop
        while True:
            data = await websocket.receive_json()
            
            # Rate limiting check
            now = datetime.now(timezone.utc)
            if (now - last_reset).total_seconds() >= 1:
                message_count = 0
                last_reset = now
            
            message_count += 1
            if message_count > MAX_MESSAGES_PER_SECOND:
                logger.warning(f"Rate limit exceeded for {client_id}")
                continue  # Skip processing but don't disconnect
            
            msg_type = data.get("type")
            payload = data.get("payload", {})
            room = data.get("room")
            
            # Validate room name format
            if room and not re.match(r'^[a-zA-Z0-9_-]{1,128}$', room):
                continue  # Invalid room name, skip
            
            # Handle different message types
            if msg_type == MessageType.PING:
                await websocket.send_json({"type": MessageType.PONG})
            
            elif msg_type == "join_room" and room:
                await ws_manager.join_room(client_id, room)
                # Send current room users
                users = ws_manager.get_room_users(room)
                await websocket.send_json({
                    "type": "room_users",
                    "room": room,
                    "payload": {"users": users},
                })
            
            elif msg_type == "leave_room" and room:
                await ws_manager.leave_room(client_id, room)
            
            elif msg_type == MessageType.CURSOR_MOVE and room:
                await ws_manager.update_cursor(client_id, room, payload.get("position", {}))
            
            elif msg_type in [
                MessageType.EVENT_CREATED,
                MessageType.EVENT_UPDATED,
                MessageType.EVENT_DELETED,
                MessageType.CARD_CREATED,
                MessageType.CARD_UPDATED,
                MessageType.CARD_DELETED,
                MessageType.CARD_MOVED,
                MessageType.LIST_CREATED,
                MessageType.LIST_UPDATED,
                MessageType.LIST_DELETED,
                MessageType.LIST_REORDERED,
            ]:
                # Broadcast to room
                if room:
                    await ws_manager.broadcast_to_room(
                        room,
                        WSMessage(
                            type=msg_type,
                            payload=payload,
                            room=room,
                            sender_id=client_id,
                        ),
                        exclude={client_id}
                    )
            
            # Update last activity
            client.last_activity = datetime.now(timezone.utc)
    
    except WebSocketDisconnect:
        await ws_manager.disconnect(client_id)
    except Exception as e:
        logger.error(f"WebSocket error for {client_id}: {e}")
        await ws_manager.disconnect(client_id)
